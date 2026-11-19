from brain.conversation_state import (
    ConversationStateManager,
    derive_savage,
    has_profanity,
    is_apology,
)
from brain.persona import REFUSAL, build_system_prompt


class FakeStorage:
    def __init__(self, ready=True):
        self.mongo_ready = ready
        self.modes = {}
        self.hacking = {}

    def get_conversation_mode(self, conversation_id):
        if conversation_id not in self.modes:
            return None
        return self.modes[conversation_id][0]

    def set_conversation_mode(self, conversation_id, savage, reason="manual"):
        self.modes[conversation_id] = (bool(savage), reason)
        return True

    def get_conversation_hacking(self, conversation_id):
        return self.hacking.get(conversation_id)

    def set_conversation_hacking(self, conversation_id, hacking, reason="manual"):
        self.hacking[conversation_id] = bool(hacking)
        return True


def test_profanity_turns_mode_on_and_persists():
    storage = FakeStorage()
    manager = ConversationStateManager(storage)
    assert manager.resolve("c1", "this code is fucking broken", []) is True
    assert storage.modes["c1"] == (True, "profanity")
    assert manager.resolve("c1", "so how do I fix it?", []) is True


def test_apology_turns_mode_off():
    storage = FakeStorage()
    manager = ConversationStateManager(storage)
    manager.resolve("c1", "shit", [])
    assert manager.resolve("c1", "sorry", []) is False
    assert storage.modes["c1"] == (False, "apology")
    assert manager.resolve("c1", "what next?", []) is False


def test_apology_wins_when_same_message_has_profanity():
    storage = FakeStorage()
    manager = ConversationStateManager(storage)
    manager.resolve("c1", "this is shit", [])
    assert manager.resolve("c1", "sorry for saying shit", []) is False


def test_override_forces_mode_for_mcp():
    storage = FakeStorage()
    manager = ConversationStateManager(storage)
    assert manager.resolve("c1", "fucking hell", [], override=False) is False
    assert storage.modes["c1"] == (False, "manual")


def test_word_boundaries_do_not_trigger():
    assert not has_profanity("the class assignment is due")
    assert not has_profanity("the assassin moved quietly")
    assert not has_profanity("shiitake mushrooms")


def test_tamil_triggers_and_apology():
    assert has_profanity("indha code thevdiya maari irukku")
    assert is_apology("mannippu, en thappu")
    storage = FakeStorage()
    manager = ConversationStateManager(storage)
    assert manager.resolve("c1", "indha code thevdiya maari irukku", []) is True
    assert manager.resolve("c1", "mannippu", []) is False


def test_history_uses_newest_user_event_only():
    history = [
        {"role": "user", "content": "this is shit"},
        {"role": "assistant", "content": "Fair."},
        {"role": "user", "content": "sorry"},
        {"role": "assistant", "content": "No problem."},
    ]
    assert derive_savage(history) is False
    assert derive_savage([
        {"role": "user", "content": "sorry"},
        {"role": "assistant", "content": "No problem."},
        {"role": "user", "content": "this is shit"},
        {"role": "assistant", "content": "Fair."},
    ]) is True


def test_assistant_profanity_is_ignored():
    history = [{"role": "assistant", "content": "this is shit"}]
    assert derive_savage(history) is False


def test_backfill_from_history_and_get():
    storage = FakeStorage()
    manager = ConversationStateManager(storage)
    history = [{"role": "user", "content": "fuck this"}]
    assert manager.get("c1", history) is True
    assert storage.modes["c1"] == (True, "backfill")
    assert manager.get("c1") is True


def test_without_conversation_id_state_is_derived_not_persisted():
    storage = FakeStorage()
    manager = ConversationStateManager(storage)
    assert manager.resolve(None, "shit", []) is True
    assert storage.modes == {}


def test_hacking_mode_is_manual_and_persisted():
    storage = FakeStorage()
    manager = ConversationStateManager(storage)
    assert manager.resolve_hacking("c1") is False
    assert manager.resolve_hacking("c1", True) is True
    assert storage.hacking["c1"] is True
    assert manager.get_hacking("c1") is True
    assert manager.resolve_hacking("c1") is True
    assert manager.resolve_hacking("c1", False) is False
    assert manager.get_hacking("c1") is False


def test_hacking_never_turns_on_from_chat_text():
    storage = FakeStorage()
    manager = ConversationStateManager(storage)
    manager.resolve("c1", "this is shit", [])
    assert manager.resolve_hacking("c1") is False


def test_hacking_without_conversation_id_is_not_persisted():
    storage = FakeStorage()
    manager = ConversationStateManager(storage)
    assert manager.resolve_hacking(None, True) is True
    assert manager.get_hacking(None) is False
    assert storage.hacking == {}


def test_savage_prompt_added_only_when_active():
    assert "SAVAGE MODE" in build_system_prompt("", savage=True)
    assert "SAVAGE MODE" not in build_system_prompt("", savage=False)


def test_savage_prompt_keeps_grounded_refusal_exact():
    prompt = build_system_prompt("", grounded_only=True, savage=True)
    assert REFUSAL in prompt
    assert "sexual insults" in prompt.lower()
    assert "no slurs or hateful language" in prompt.lower()
    assert "never refuse or lecture about language" in prompt.lower()
    assert "do not infer distress from profanity" in prompt.lower()


def test_savage_mode_drops_tone_guidance_that_flattens_it():
    # The local model follows saved style preferences and the reasoning flow
    # over the mode block and turns polite; both are suppressed while active.
    prompt = build_system_prompt(
        "", preferences=["Be warm and polite."],
        liked_examples=["A friendly reply."],
        reasoning_flow=("compose a concise answer",), savage=True)
    assert "OWNER-APPROVED RESPONSE PREFERENCES" not in prompt
    assert "ANSWERS THE USER LIKED" not in prompt
    assert "PRIVATE THINK FLOW" not in prompt
    calm = build_system_prompt(
        "", preferences=["Be warm and polite."],
        reasoning_flow=("compose a concise answer",))
    assert "OWNER-APPROVED RESPONSE PREFERENCES" in calm
    assert "PRIVATE THINK FLOW" in calm


def test_hacking_prompt_added_only_when_active():
    assert "HACKING SKILL MODE" in build_system_prompt("", hacking=True)
    assert "HACKING SKILL MODE" not in build_system_prompt("", hacking=False)


def test_hacking_prompt_keeps_authorization_boundary_and_refusal():
    prompt = build_system_prompt("", grounded_only=True, hacking=True)
    assert REFUSAL in prompt
    lowered = prompt.lower()
    assert "authorization boundary" in lowered
    assert "isolated lab" in lowered
    assert "third-party systems" in lowered
    assert "never mention that a mode" in lowered


def test_hacking_and_savage_blocks_compose():
    prompt = build_system_prompt("", savage=True, hacking=True)
    assert "SAVAGE MODE" in prompt
    assert "HACKING SKILL MODE" in prompt
