from brain import persona


def test_persona_has_female_name():
    assert persona.NAME == "Diya"
    assert persona.NAME in persona.PERSONA_PROMPT
    assert persona.NAME in persona.INTRO


def test_persona_uses_her_name_when_asked():
    p = persona.PERSONA_PROMPT.lower()
    assert 'identify yourself as "i am diya"' in p
    assert "tell about yourself" in p


def test_persona_is_kind_and_warm():
    p = persona.PERSONA_PROMPT.lower()
    assert "kind" in p
    assert "warm" in p


def test_generative_ai_questions_get_accurate_capability_answer():
    question = "Can I use you as a generative AI model?"
    assert persona.is_self_question(question)
    answer = persona.self_response(question, "Nemotron")
    assert "generative AI assistant" in answer
    assert "generate text" in answer
    assert "requires a separate generation tool" in answer
    assert "need to use a dedicated gen AI service" not in answer


def test_build_question_distinguishes_using_diyaa_from_training_a_model():
    question = "what are thing need u need to make u a gen ai"
    assert persona.is_self_question(question)
    answer = persona.self_response(question, "Nemotron")
    assert "do not need to train me" in answer
    assert "already use the Nemotron generative language model" in answer
    assert "building a brand-new foundation model" in answer


def test_kindness_never_overrides_grounding():
    prompt = persona.build_system_prompt("ctx", grounded_only=True)
    assert "Answer only from the CONTEXT below" in prompt
    assert persona.REFUSAL in prompt
    assert "never invent facts" in prompt


def test_open_ended_ask_detects_vague_help_requests():
    for question in ("I need a breakthrough.",
                     "i need a breakthrought to the diya",
                     "I'm stuck.",
                     "I feel overwhelmed",
                     "Help me get unstuck",
                     "give me some ideas",
                     "Where do I start?",
                     "help me plan my week",
                     "What should I do?"):
        assert persona.is_open_ended_ask(question), question


def test_open_ended_ask_ignores_concrete_questions():
    for question in ("What is TCP?",
                     "What does HTTP 404 mean?",
                     "According to my notes, when is the launch?",
                     "Open YouTube",
                     "Set a reminder for 6pm",
                     "Explain the OWASP Top 10"):
        assert not persona.is_open_ended_ask(question), question


def test_focus_contract_applies_to_open_ended_asks():
    prompt = persona.build_system_prompt("", focus=True)
    lowered = prompt.lower()
    assert "open-ended request contract" in lowered
    assert "tell me what you're trying to achieve" in lowered
    assert "three specific moves" in lowered
    assert persona.focus_prompt() in prompt


def test_focus_contract_is_absent_by_default():
    assert "OPEN-ENDED REQUEST CONTRACT" not in persona.build_system_prompt("")


def test_substantive_workflow_covers_reasoning_and_caretaker_tasks():
    prompt = persona.build_system_prompt("").lower()
    for requirement in (
        "constraints, and deadline",
        "priorities, dependencies, risks",
        "task's status, blockers, and next action",
        "ask before consequential actions",
        "verify important results",
        "what is done, what remains, blockers, uncertainty",
        "not hidden chain-of-thought",
    ):
        assert requirement in prompt


def test_security_persona_prioritizes_defensive_incident_response():
    prompt = persona.build_system_prompt("").lower()
    hacking_prompt = persona.build_system_prompt("", hacking=True).lower()
    assert "prioritize defensive incident response" in prompt
    assert "do not recommend retaliation or hacking back" in prompt
    assert "do not interpret phrases like 'reverse hack' as permission to retaliate" in hacking_prompt


def test_reasoning_flow_consistently_scopes_research_and_progress_reports():
    prompt = persona.build_system_prompt("", reasoning_flow=("verify",)).lower()
    assert "high-stakes health, legal, or financial guidance" in prompt
    assert "search the web when the request needs current information" in prompt
    assert "for multi-step or caretaker work, report what is done" in prompt
