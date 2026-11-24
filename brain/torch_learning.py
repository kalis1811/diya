"""Small, opt-in PyTorch reranker for owner-approved answer examples.

Training uses only explicitly marked helpful examples. Until there are enough
distinct examples and a held-out check passes, callers keep the existing
keyword-based ranking.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import logging
import math
from pathlib import Path
import re
from typing import Any

_QUESTION_RE = re.compile(
    r"^Question:\s*(.*?)\s+Liked answer style:\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)
_WORD_RE = re.compile(r"[\w'-]+", re.UNICODE)
_STOPWORDS = frozenset(
    "a an and are as at be been but by did do does for from has have how i in is it "
    "its my of on or that the their them this to was we were what when where which "
    "who why with you your question liked answer style".split()
)
_FORMAT_VERSION = 1
_FEATURE_COUNT = 4
_DEFAULT_MIN_EXAMPLES = 20
_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FeedbackExample:
    memory_id: str
    question: str
    text: str
    scope: str


@dataclass(frozen=True)
class TrainingReport:
    status: str
    examples: int
    training_pairs: int = 0
    validation_questions: int = 0
    baseline_top1: float | None = None
    model_top1: float | None = None
    device: str | None = None
    artifact: str | None = None


def _parse_example(record: dict[str, Any]) -> FeedbackExample | None:
    if record.get("kind") != "example" or not isinstance(record.get("text"), str):
        return None
    match = _QUESTION_RE.match(record["text"].strip())
    if not match:
        return None
    question = " ".join(match.group(1).split())
    if not question:
        return None
    return FeedbackExample(
        memory_id=str(record.get("id", "")),
        question=question,
        text=record["text"],
        scope=str(record.get("scope") or "question"),
    )


def extract_feedback_examples(records: list[dict[str, Any]]) -> list[FeedbackExample]:
    """Return distinct questions that received explicit helpful feedback."""
    examples: dict[str, FeedbackExample] = {}
    for record in records:
        example = _parse_example(record)
        if example is None:
            continue
        key = " ".join(_WORD_RE.findall(example.question.casefold()))
        if key:
            examples.setdefault(key, example)
    return list(examples.values())


def _fingerprint(records: list[dict[str, Any]]) -> str:
    material = sorted(
        (str(row.get("id", "")), str(row.get("text", "")), str(row.get("scope", "")))
        for row in records if row.get("kind") == "example"
    )
    encoded = json.dumps(material, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _tokens(text: str) -> set[str]:
    return {word.casefold() for word in _WORD_RE.findall(text)
            if len(word) > 2 and word.casefold() not in _STOPWORDS}


def _char_ngrams(text: str) -> set[str]:
    normalized = " ".join(text.casefold().split())
    return {normalized[index:index + 3] for index in range(max(0, len(normalized) - 2))}


def _features(query: str, candidate_question: str) -> list[float]:
    query_words = _tokens(query)
    candidate_words = _tokens(candidate_question)
    shared = len(query_words & candidate_words)
    union = len(query_words | candidate_words)
    word_jaccard = shared / union if union else 0.0
    query_coverage = shared / len(query_words) if query_words else 0.0

    query_grams = _char_ngrams(query)
    candidate_grams = _char_ngrams(candidate_question)
    gram_union = len(query_grams | candidate_grams)
    char_jaccard = (len(query_grams & candidate_grams) / gram_union
                    if gram_union else 0.0)
    max_length = max(len(query_words), len(candidate_words))
    length_balance = min(len(query_words), len(candidate_words)) / max_length if max_length else 0.0
    return [word_jaccard, query_coverage, char_jaccard, length_balance]


def _make_model(torch):
    nn = torch.nn
    return nn.Sequential(
        nn.Linear(_FEATURE_COUNT, 8),
        nn.Tanh(),
        nn.Linear(8, 4),
        nn.Tanh(),
        nn.Linear(4, 1),
    )


def _device_for(torch, requested: str) -> str:
    if requested not in {"auto", "cpu", "cuda"}:
        raise ValueError("device must be 'auto', 'cpu', or 'cuda'")
    if requested == "cpu":
        return "cpu"
    available = bool(torch.cuda.is_available())
    if requested == "cuda" and not available:
        raise RuntimeError("CUDA was requested, but PyTorch cannot access a CUDA device")
    if not available:
        return "cpu"
    if requested == "cuda":
        return "cuda"
    free_bytes, _total_bytes = torch.cuda.mem_get_info()
    return "cuda" if free_bytes >= 1024 ** 3 else "cpu"


def _training_pairs(examples: list[FeedbackExample], indices: list[int]):
    features: list[list[float]] = []
    labels: list[float] = []
    for index in indices:
        query = examples[index].question
        features.append(_features(query, examples[index].question))
        labels.append(1.0)
        negatives = [other for other in indices if other != index
                     and _features(query, examples[other].question)[0] <= 0.35]
        negatives.sort(key=lambda other: (
            _features(query, examples[other].question)[0],
            examples[other].memory_id,
        ))
        for other in negatives[:8]:
            features.append(_features(query, examples[other].question))
            labels.append(0.0)
    return features, labels


def _top1_accuracy(examples, query_indices, score):
    if not query_indices:
        return 0.0
    correct = 0
    for query_index in query_indices:
        query = examples[query_index].question
        candidates = [index for index in range(len(examples)) if index != query_index]
        ranked = sorted(candidates, key=lambda index: (
            score(query, examples[index].question), examples[index].memory_id
        ), reverse=True)
        if ranked and score(query, examples[ranked[0]].question) > score(
                query, examples[query_index].question):
            # A negative candidate outranked the known relevant example.
            continue
        correct += 1
    return correct / len(query_indices)


def train_feedback_ranker(
    records: list[dict[str, Any]],
    artifact: Path,
    *,
    min_examples: int = _DEFAULT_MIN_EXAMPLES,
    device: str = "auto",
) -> TrainingReport:
    """Train only on explicit helpful feedback and promote after holdout parity."""
    examples = extract_feedback_examples(records)
    if len(examples) < min_examples:
        return TrainingReport("insufficient_data", len(examples))
    if min_examples < 8:
        raise ValueError("min_examples must be at least 8 for a meaningful holdout")

    ordered = sorted(examples, key=lambda item: hashlib.sha256(
        item.question.casefold().encode("utf-8")).hexdigest())
    validation_count = max(4, math.ceil(len(ordered) * 0.2))
    train_indices = list(range(len(ordered) - validation_count))
    validation_indices = list(range(len(ordered) - validation_count, len(ordered)))
    features, labels = _training_pairs(ordered, train_indices)
    if not features or not any(label == 0.0 for label in labels):
        return TrainingReport("insufficient_negative_pairs", len(examples))

    try:
        import torch
    except ImportError as exc:
        raise RuntimeError(
            "Install Diya's CUDA PyTorch extra before training: "
            "uv sync --extra pytorch-cu128"
        ) from exc

    selected_device = _device_for(torch, device)
    torch.manual_seed(23)
    model = _make_model(torch).to(selected_device)
    x = torch.tensor(features, dtype=torch.float32, device=selected_device)
    y = torch.tensor(labels, dtype=torch.float32, device=selected_device).reshape(-1, 1)
    optimizer = torch.optim.Adam(model.parameters(), lr=0.025, weight_decay=0.01)
    loss_function = torch.nn.BCEWithLogitsLoss()
    model.train()
    previous_threads = torch.get_num_threads()
    torch.set_num_threads(1)
    try:
        for _epoch in range(100):
            optimizer.zero_grad(set_to_none=True)
            loss = loss_function(model(x), y)
            loss.backward()
            optimizer.step()
    finally:
        torch.set_num_threads(previous_threads)

    model.eval()
    with torch.no_grad():
        def model_score(query, candidate):
            values = torch.tensor([_features(query, candidate)], dtype=torch.float32,
                                  device=selected_device)
            return float(torch.sigmoid(model(values)).item())

        baseline = _top1_accuracy(
            ordered, validation_indices,
            lambda query, candidate: _features(query, candidate)[0],
        )
        learned = _top1_accuracy(ordered, validation_indices, model_score)

    if learned < max(0.6, baseline):
        return TrainingReport(
            "holdout_not_better_than_baseline", len(examples), len(features),
            len(validation_indices), baseline, learned, selected_device,
        )

    target = Path(artifact)
    target.parent.mkdir(parents=True, exist_ok=True)
    checkpoint = {
        "format_version": _FORMAT_VERSION,
        "feature_count": _FEATURE_COUNT,
        "feedback_fingerprint": _fingerprint(records),
        "state_dict": {key: value.detach().cpu() for key, value in model.state_dict().items()},
        "baseline_top1": baseline,
        "model_top1": learned,
    }
    temporary = target.with_name(target.name + ".tmp")
    torch.save(checkpoint, temporary)
    temporary.replace(target)
    return TrainingReport(
        "trained", len(examples), len(features), len(validation_indices),
        baseline, learned, selected_device, str(target),
    )


def rank_feedback_examples(
    query: str,
    records: list[dict[str, Any]],
    artifact: Path,
    limit: int,
) -> list[str] | None:
    """Rank eligible helpful examples; None means use the existing ranker."""
    target = Path(artifact)
    if limit < 1 or not target.is_file():
        return None
    examples = [example for record in records
                if (example := _parse_example(record)) is not None]
    if not examples:
        return None
    try:
        import torch
        from brain.memory import memory_scope, scope_applies

        examples = [example for example in examples
                    if not (memory_scope({"text": example.text, "kind": "example",
                                          "scope": example.scope}).startswith("topic:")
                            and not scope_applies(example.scope, query))]
        if not examples:
            return []

        checkpoint = torch.load(target, map_location="cpu", weights_only=True)
        if (checkpoint.get("format_version") != _FORMAT_VERSION
                or checkpoint.get("feature_count") != _FEATURE_COUNT
                or checkpoint.get("feedback_fingerprint") != _fingerprint(records)):
            return None
        model = _make_model(torch)
        model.load_state_dict(checkpoint["state_dict"])
        model.eval()
        with torch.no_grad():
            scored = []
            for position, example in enumerate(examples):
                values = torch.tensor([_features(query, example.question)], dtype=torch.float32)
                score = float(torch.sigmoid(model(values)).item())
                if score >= 0.5:
                    scored.append((score, -position, example.text))
        scored.sort(reverse=True)
        return [text for _score, _position, text in scored[:limit]]
    except Exception:
        _logger.warning("PyTorch feedback ranker failed; using keyword ranking.", exc_info=True)
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Train Diya's feedback-example ranker")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    args = parser.parse_args()
    from brain.config import get_settings
    from brain.storage import get_storage

    settings = get_settings()
    storage = get_storage(settings)
    artifact = settings.memory_path.with_name("torch-feedback-ranker.pt")
    report = train_feedback_ranker(storage.get_all(), artifact, device=args.device)
    print(json.dumps({
        "status": report.status,
        "feedback_examples": report.examples,
        "training_pairs": report.training_pairs,
        "validation_questions": report.validation_questions,
        "baseline_top1": report.baseline_top1,
        "model_top1": report.model_top1,
        "device": report.device,
        "artifact": report.artifact,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
