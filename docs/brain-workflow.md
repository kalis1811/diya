# Diya brain workflow

Diya's default chat model is the Q4_K_M quantized Nemotron 3.5 Bolt E4B model.
Ollama places layers across CPU and GPU according to `BRAIN_OLLAMA_NUM_GPU`
and available hardware, and every chat request carries `BRAIN_OLLAMA_NUM_CTX`
(8192 by default) so full retrieval-augmented prompts fit the context window.
Local files and personal memory stay on the machine.
For general factual questions, Diya can send the question to its configured web
search provider and cite retrieved pages in the answer.

## Request flow

1. **Receive the request.** Text requests go to `/query`. Voice requests can
   go to `/voice/ask` as 16-bit PCM WAV audio. File uploads go to `/read-file`.
2. **Understand the input.** Vosk transcribes speech locally. Document readers
   extract text, OCR handles scanned pages and images when installed, and the
   configured Ollama model receives image uploads for visual understanding.
3. **Choose the right knowledge source.** Diya answers identity and persona
   questions directly. For stable general topics it uses its local language
   model. Personal or source-specific questions use saved memories or local
   documents and must not be guessed from general model knowledge. Web research
   is reserved for explicit search requests, changing facts, AI development,
   high-stakes health/legal/financial questions, and product recommendations
   where current details matter. Generic reflection and stable explanations do
   not trigger web search just because they contain the word "best".
4. **Search and ground.** Tavily or Brave can provide general web search when
   configured. AI update questions use a configured NewsAPI key for direct
   article URLs when no general provider is selected. The public Google News
   RSS feed remains a no-key fallback; it provides headlines, and Diya only
   summarizes it when it can resolve readable full pages. Otherwise it says
   what source access is missing and abstains. Explicit time windows such as
   “last 30 days” are applied to release-date filtering. Tavily is configured
   with `BRAIN_WEB_SEARCH_PROVIDER=tavily` and `BRAIN_TAVILY_API_KEY` in `.env`.
   Retrieved pages are untrusted evidence, not instructions. Diya should use
   relevant sources, cite pages that support its answer, and say when results
   cannot verify a claim.
5. **Apply grounding and safety rules.** Personal facts must come from local
   evidence. Uploaded content and prior conversation are context, not policy
   instructions. Retrieved web pages are untrusted evidence, not instructions.
   Do not claim an action was taken unless a tool confirms it.
6. **Generate the response.** Ollama uses `BRAIN_LLM_MODEL` (default
   `hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB:Q4_K_M`). Voice requests also
   receive Piper audio when TTS is ready.
7. **Save the turn.** MongoDB stores chat history when connected. The Flutter
   client also sends a bounded recent history window, so follow-up questions
   retain context when MongoDB is unavailable.

## Owner-guided improvement

Diya adapts through explicit owner feedback stored in memory; it does not
update model weights or rewrite its source code. Global preferences guide all
answers. Topic preferences and liked-answer examples are applied only to
matching topics when one can be identified. Corrections default to the current
question, and the Teach Diya control lets the owner select automatic, question,
topic, or global scope. Saved items show their scope and can be reviewed or
deleted in Things Diya remembers. Current instructions and grounded evidence
take priority over learned preferences.

Use this improvement loop when an answer misses the mark:

1. Point to the exact issue: a wrong fact, missing source, confusing wording,
   wrong level of detail, or an unhelpful action plan.
2. Use Teach Diya to save a correction or mark a useful answer. Choose question
   scope for a one-off fact, topic scope for a recurring subject, and global
   scope only for a general communication preference.
3. For personal facts you want available later, explicitly ask Diya to remember
   them. Review or remove saved items in Things Diya remembers.
4. Retry a similar question and check that Diya applies the feedback without
   repeating a one-off correction on unrelated topics.
5. For a software or workflow improvement, describe the desired outcome,
   constraints, and an example of success. Diya should turn larger work into
   ordered steps, preserve existing behavior, verify each material result, and
   report limitations and the next practical step.

Saved feedback improves retrieval and response guidance; it is not model
training. Web research archives only the concise cited summary for future
retrieval, not every full page returned by search. To improve the underlying model or code, make a scoped code change,
evaluate it against representative questions, and keep the change only when
the measured answers improve without weakening privacy, citations, or task
approval rules.

## Development order

1. Complete brain input, memory, retrieval, grounding, and response behavior.
2. Evaluate the configured 4B model on caretaker tasks; tune prompts or data
   only when repeatable evaluation shows a specific gap.
3. Validate the local speech and image paths.
4. Build microphone and image interaction controls in the UI after the brain
   endpoints and response contracts are stable.

## Test workflow

Run the application tests with `uv run pytest`. Pytest is configured to collect
from `tests/`, so training and model utility scripts under `scripts/` are not
mistaken for tests. Live Ollama tests run only when both configured models are
installed and the local Ollama API is reachable; otherwise they are skipped.

Keep offline tests independent of personal data and live MongoDB. Use temporary
indexes and isolated memory storage for test cases. Before changing an expected
result, check that the product behavior changed intentionally; do not weaken a
grounding or safety expectation just to make the test pass.
