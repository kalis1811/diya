import os
import warnings
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

_DEFAULTS = {
    "BRAIN_OLLAMA_HOST": "http://localhost:11434",
    "BRAIN_LLM_MODEL": "hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB:Q4_K_M",
    "BRAIN_LLM_PROVIDER": "ollama",
    "BRAIN_OLLAMA_NUM_GPU": "",
    "BRAIN_EMBED_BACKEND": "ollama",
    "BRAIN_EMBED_MODEL": "qwen3-embedding:0.6b",
    "BRAIN_SIE_URL": "http://localhost:8080",
    "BRAIN_CHUNK_SIZE": "512",
    "BRAIN_CHUNK_OVERLAP": "50",
    "BRAIN_TOP_K": "5",
    "BRAIN_API_PORT": "8400",
    "BRAIN_API_HOST": "127.0.0.1",
    "BRAIN_MCP_PUBLIC_URL": "",
    "BRAIN_MCP_HTTP_HOST": "127.0.0.1",
    "BRAIN_MCP_HTTP_PORT": "8401",
    "BRAIN_KEEP_ALIVE": "30m",
    "BRAIN_DEEP_THINK_MAX_TOKENS": "3072",
    "BRAIN_MIN_SCORE": "0.25",
    "BRAIN_TTS_ENGINE": "auto",
    "BRAIN_STT_ENGINE": "auto",
    "BRAIN_PIPER_EXE": "",
    "BRAIN_PIPER_VOICE": "en_US-amy-medium",
    "BRAIN_PIPER_TAMIL_VOICE": "",
    "BRAIN_PIPER_LENGTH_SCALE": "1.0",
    "BRAIN_PIPER_SENTENCE_SILENCE": "0.2",
    "BRAIN_PIPER_TIMEOUT_SECONDS": "60",
    "BRAIN_PHONON_MODEL": "hf://gradium/phonon-40m-en",
    "BRAIN_PHONON_VOICE": "",
    "BRAIN_PHONON_QUANT": "q8_0",
    "BRAIN_HF_TOKEN": "",
    "BRAIN_VOICE_WARMUP": "on",
    "BRAIN_TTS_CACHE_ENTRIES": "64",
    "BRAIN_VOSK_MODEL": "vosk-model-small-en-us-0.15",
    "BRAIN_VOSK_LANGUAGE": "en",
    "BRAIN_WHISPER_MODEL": "small",
    "BRAIN_WHISPER_DEVICE": "cpu",
    "BRAIN_WHISPER_COMPUTE_TYPE": "int8",
    "BRAIN_VAD_THRESHOLD": "0.025",
    "BRAIN_VAD_SILENCE_MS": "700",
    "BRAIN_VAD_MIN_SPEECH_MS": "350",
    "BRAIN_VAD_MAX_UTTERANCE_SECONDS": "30",
    "BRAIN_MONGODB_URI": "mongodb://127.0.0.1:27017",
    "BRAIN_MONGODB_DATABASE": "diya",
    "BRAIN_ADMIN_USERNAME": "admin",
    "BRAIN_ADMIN_PASSWORD": "",
    "BRAIN_USER_NAME": "",
    "BRAIN_AUTONOMY_LEVEL": "0",
    "BRAIN_AGENT_LOW_RISK_TOOLS": "news.search,memory.search,knowledge.search,calendar.list_events,gmail.search,web.research,project.search,project.read,project.inventory,project.chat_flow",
    "BRAIN_GOOGLE_CLIENT_ID": "",
    "BRAIN_GOOGLE_CLIENT_SECRET": "",
    "BRAIN_GOOGLE_OAUTH_REDIRECT": "http://127.0.0.1:8400/",
    "BRAIN_NEWS_API_KEY": "",
    "BRAIN_NEWS_COUNTRY": "in",
    "BRAIN_WEB_SEARCH_PROVIDER": "newsapi",
    "BRAIN_BRAVE_SEARCH_API_KEY": "",
    "BRAIN_TAVILY_API_KEY": "",
    "BRAIN_WHATSAPP_DEFAULT_PHONE": "",
    "BRAIN_SENTINEL_ENABLED": "off",
    "BRAIN_SENTINEL_RETENTION_DAYS": "30",
    "BRAIN_SENTINEL_POLL_SECONDS": "15",
    "BRAIN_SENTINEL_DIR": "",
    "BRAIN_SENTINEL_PROTECTED_PATHS": "",
    "BRAIN_SENTINEL_FIREWALL_RULES": "off",
}


def _load_dotenv() -> None:
    env_file = PROJECT_ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


@dataclass(frozen=True)
class Settings:
    ollama_host: str = _DEFAULTS["BRAIN_OLLAMA_HOST"]
    llm_model: str = _DEFAULTS["BRAIN_LLM_MODEL"]
    llm_provider: str = _DEFAULTS["BRAIN_LLM_PROVIDER"]
    ollama_num_gpu: int | None = None
    ollama_num_ctx: int = 8192
    embed_backend: str = _DEFAULTS["BRAIN_EMBED_BACKEND"]
    embed_model: str = _DEFAULTS["BRAIN_EMBED_MODEL"]
    sie_url: str = _DEFAULTS["BRAIN_SIE_URL"]
    index_path: Path = PROJECT_ROOT / "data" / "index"
    raw_dir: Path = PROJECT_ROOT / "data" / "raw"
    chunk_size: int = int(_DEFAULTS["BRAIN_CHUNK_SIZE"])
    chunk_overlap: int = int(_DEFAULTS["BRAIN_CHUNK_OVERLAP"])
    top_k: int = int(_DEFAULTS["BRAIN_TOP_K"])
    api_port: int = int(_DEFAULTS["BRAIN_API_PORT"])
    api_host: str = _DEFAULTS["BRAIN_API_HOST"]
    mcp_public_url: str = _DEFAULTS["BRAIN_MCP_PUBLIC_URL"]
    mcp_http_host: str = _DEFAULTS["BRAIN_MCP_HTTP_HOST"]
    mcp_http_port: int = int(_DEFAULTS["BRAIN_MCP_HTTP_PORT"])
    mcp_oauth_store: Path = PROJECT_ROOT / "data" / "secrets" / "mcp_oauth.json"
    keep_alive: str = _DEFAULTS["BRAIN_KEEP_ALIVE"]
    deep_think_max_tokens: int = int(_DEFAULTS["BRAIN_DEEP_THINK_MAX_TOKENS"])
    min_score: float = float(_DEFAULTS["BRAIN_MIN_SCORE"])
    tts_engine: str = _DEFAULTS["BRAIN_TTS_ENGINE"]
    stt_engine: str = _DEFAULTS["BRAIN_STT_ENGINE"]
    piper_exe: str = _DEFAULTS["BRAIN_PIPER_EXE"]
    piper_voice: str = _DEFAULTS["BRAIN_PIPER_VOICE"]
    piper_tamil_voice: str = _DEFAULTS["BRAIN_PIPER_TAMIL_VOICE"]
    piper_length_scale: float = float(_DEFAULTS["BRAIN_PIPER_LENGTH_SCALE"])
    piper_sentence_silence: float = float(_DEFAULTS["BRAIN_PIPER_SENTENCE_SILENCE"])
    piper_timeout_seconds: int = int(_DEFAULTS["BRAIN_PIPER_TIMEOUT_SECONDS"])
    phonon_model: str = _DEFAULTS["BRAIN_PHONON_MODEL"]
    phonon_voice: str = _DEFAULTS["BRAIN_PHONON_VOICE"]
    phonon_quant: str = _DEFAULTS["BRAIN_PHONON_QUANT"]
    hf_token: str = _DEFAULTS["BRAIN_HF_TOKEN"]
    voice_warmup: bool = True
    tts_cache_entries: int = int(_DEFAULTS["BRAIN_TTS_CACHE_ENTRIES"])
    vosk_model: str = _DEFAULTS["BRAIN_VOSK_MODEL"]
    vosk_language: str = _DEFAULTS["BRAIN_VOSK_LANGUAGE"]
    whisper_model: str = _DEFAULTS["BRAIN_WHISPER_MODEL"]
    whisper_device: str = _DEFAULTS["BRAIN_WHISPER_DEVICE"]
    whisper_compute_type: str = _DEFAULTS["BRAIN_WHISPER_COMPUTE_TYPE"]
    vad_threshold: float = float(_DEFAULTS["BRAIN_VAD_THRESHOLD"])
    vad_silence_ms: int = int(_DEFAULTS["BRAIN_VAD_SILENCE_MS"])
    vad_min_speech_ms: int = int(_DEFAULTS["BRAIN_VAD_MIN_SPEECH_MS"])
    vad_max_utterance_seconds: int = int(_DEFAULTS["BRAIN_VAD_MAX_UTTERANCE_SECONDS"])
    mongodb_uri: str = _DEFAULTS["BRAIN_MONGODB_URI"]
    mongodb_database: str = _DEFAULTS["BRAIN_MONGODB_DATABASE"]
    admin_username: str = _DEFAULTS["BRAIN_ADMIN_USERNAME"]
    admin_password: str = _DEFAULTS["BRAIN_ADMIN_PASSWORD"]
    user_name: str = _DEFAULTS["BRAIN_USER_NAME"]
    autonomy_level: int = int(_DEFAULTS["BRAIN_AUTONOMY_LEVEL"])
    agent_low_risk_tools: tuple[str, ...] = tuple(
        item.strip() for item in _DEFAULTS["BRAIN_AGENT_LOW_RISK_TOOLS"].split(",") if item.strip())
    google_client_id: str = _DEFAULTS["BRAIN_GOOGLE_CLIENT_ID"]
    google_client_secret: str = _DEFAULTS["BRAIN_GOOGLE_CLIENT_SECRET"]
    google_oauth_redirect: str = _DEFAULTS["BRAIN_GOOGLE_OAUTH_REDIRECT"]
    news_api_key: str = _DEFAULTS["BRAIN_NEWS_API_KEY"]
    news_country: str = _DEFAULTS["BRAIN_NEWS_COUNTRY"]
    web_search_provider: str = _DEFAULTS["BRAIN_WEB_SEARCH_PROVIDER"]
    brave_search_api_key: str = _DEFAULTS["BRAIN_BRAVE_SEARCH_API_KEY"]
    tavily_api_key: str = _DEFAULTS["BRAIN_TAVILY_API_KEY"]
    whatsapp_default_phone: str = _DEFAULTS["BRAIN_WHATSAPP_DEFAULT_PHONE"]
    sentinel_enabled: bool = False
    sentinel_retention_days: int = int(_DEFAULTS["BRAIN_SENTINEL_RETENTION_DAYS"])
    sentinel_poll_seconds: int = int(_DEFAULTS["BRAIN_SENTINEL_POLL_SECONDS"])
    sentinel_dir: Path = PROJECT_ROOT / "data" / "sentinel"
    sentinel_protected_paths: tuple[Path, ...] = ()
    sentinel_firewall_rules: bool = False

    def __post_init__(self) -> None:
        if self.autonomy_level not in range(4):
            raise ValueError("autonomy_level must be between 0 and 3")
        if any(not item or len(item) > 100 for item in self.agent_low_risk_tools):
            raise ValueError("agent_low_risk_tools entries must be non-empty tool names")
        if self.embed_backend not in {"ollama", "sie"}:
            raise ValueError("embed_backend must be 'ollama' or 'sie'")
        if self.llm_provider.casefold() != "ollama":
            raise ValueError("llm_provider currently supports only 'ollama'")
        if self.mcp_http_host not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("mcp_http_host must stay on loopback")
        if not 1024 <= self.mcp_http_port <= 65535:
            raise ValueError("mcp_http_port must be between 1024 and 65535")
        if self.web_search_provider.casefold() not in {
                "newsapi", "brave", "tavily", "google", "google-news-rss"}:
            raise ValueError(
                "web_search_provider must be 'newsapi', 'brave', 'tavily', or 'google-news-rss'")
        if self.stt_engine.casefold() not in {"auto", "off", "vosk", "faster-whisper"}:
            raise ValueError("stt_engine must be auto, off, vosk, or faster-whisper")
        if self.tts_engine.casefold() not in {"auto", "off", "phonon"}:
            raise ValueError("tts_engine must be auto, off, or phonon")
        if not self.phonon_model.strip():
            raise ValueError("phonon_model must name a Hugging Face model")
        if not self.phonon_quant.strip():
            raise ValueError("phonon_quant must not be empty")
        if not 0.5 <= self.piper_length_scale <= 2.0:
            raise ValueError("piper_length_scale must be between 0.5 and 2.0")
        if not 0.0 <= self.piper_sentence_silence <= 2.0:
            raise ValueError("piper_sentence_silence must be between 0 and 2 seconds")
        if self.piper_timeout_seconds not in range(5, 301):
            raise ValueError("piper_timeout_seconds must be between 5 and 300")
        if self.tts_cache_entries < 0:
            raise ValueError("tts_cache_entries must be zero or greater")
        if self.vosk_language not in {"en", "ta"}:
            raise ValueError("vosk_language must be 'en' or 'ta'")
        if self.whisper_device not in {"cpu", "cuda"}:
            raise ValueError("whisper_device must be 'cpu' or 'cuda'")
        if self.whisper_compute_type not in {"int8", "int8_float16", "float16", "float32"}:
            raise ValueError("unsupported whisper_compute_type")
        if not 0.0 < self.vad_threshold <= 1.0:
            raise ValueError("vad_threshold must be greater than 0 and at most 1")
        if self.vad_silence_ms not in range(200, 5001):
            raise ValueError("vad_silence_ms must be between 200 and 5000")
        if self.vad_min_speech_ms not in range(100, 5001):
            raise ValueError("vad_min_speech_ms must be between 100 and 5000")
        if self.vad_max_utterance_seconds not in range(5, 121):
            raise ValueError("vad_max_utterance_seconds must be between 5 and 120")
        if not 1 <= self.sentinel_retention_days <= 365:
            raise ValueError("sentinel_retention_days must be between 1 and 365")
        if not 5 <= self.sentinel_poll_seconds <= 3600:
            raise ValueError("sentinel_poll_seconds must be between 5 and 3600")
        if any(not str(path).strip() for path in self.sentinel_protected_paths):
            raise ValueError("sentinel_protected_paths entries must not be empty")

    @property
    def raw_dirs(self) -> dict[str, Path]:
        return {cat: self.raw_dir / cat for cat in ("docs", "web", "chats")}

    @property
    def memory_path(self) -> Path:
        return self.raw_dir.parent / "memory.json"

    @property
    def task_path(self) -> Path:
        return self.raw_dir.parent / "tasks.json"


@lru_cache
def get_settings() -> Settings:
    _load_dotenv()
    web_search_provider = os.environ.get(
        "BRAIN_WEB_SEARCH_PROVIDER", _DEFAULTS["BRAIN_WEB_SEARCH_PROVIDER"]
    ).strip().lower()
    if web_search_provider not in {
            "newsapi", "brave", "tavily", "google", "google-news-rss"}:
        warnings.warn(
            "Invalid BRAIN_WEB_SEARCH_PROVIDER value; using 'newsapi' settings with "
            "the no-key public RSS fallback. Put API credentials in their dedicated "
            "BRAIN_*_API_KEY setting, not in the provider setting.",
            RuntimeWarning, stacklevel=2)
        web_search_provider = "newsapi"
    return Settings(
        ollama_host=os.environ.get("BRAIN_OLLAMA_HOST", _DEFAULTS["BRAIN_OLLAMA_HOST"]),
        llm_model=os.environ.get("BRAIN_LLM_MODEL", _DEFAULTS["BRAIN_LLM_MODEL"]),
        llm_provider=os.environ.get("BRAIN_LLM_PROVIDER", _DEFAULTS["BRAIN_LLM_PROVIDER"]).lower(),
        ollama_num_gpu=(int(os.environ["BRAIN_OLLAMA_NUM_GPU"])
                        if os.environ.get("BRAIN_OLLAMA_NUM_GPU", "").strip() else None),
        ollama_num_ctx=(int(os.environ["BRAIN_OLLAMA_NUM_CTX"])
                        if os.environ.get("BRAIN_OLLAMA_NUM_CTX", "").strip() else 8192),
        embed_backend=os.environ.get("BRAIN_EMBED_BACKEND", _DEFAULTS["BRAIN_EMBED_BACKEND"]).lower(),
        embed_model=os.environ.get("BRAIN_EMBED_MODEL", _DEFAULTS["BRAIN_EMBED_MODEL"]),
        sie_url=os.environ.get("BRAIN_SIE_URL", _DEFAULTS["BRAIN_SIE_URL"]),
        index_path=Path(os.environ.get("BRAIN_INDEX_PATH", str(PROJECT_ROOT / "data" / "index"))),
        raw_dir=Path(os.environ.get("BRAIN_RAW_DIR", str(PROJECT_ROOT / "data" / "raw"))),
        chunk_size=int(os.environ.get("BRAIN_CHUNK_SIZE", _DEFAULTS["BRAIN_CHUNK_SIZE"])),
        chunk_overlap=int(os.environ.get("BRAIN_CHUNK_OVERLAP", _DEFAULTS["BRAIN_CHUNK_OVERLAP"])),
        top_k=int(os.environ.get("BRAIN_TOP_K", _DEFAULTS["BRAIN_TOP_K"])),
        api_port=int(os.environ.get("BRAIN_API_PORT", _DEFAULTS["BRAIN_API_PORT"])),
        api_host=os.environ.get("BRAIN_API_HOST", _DEFAULTS["BRAIN_API_HOST"]),
        mcp_public_url=os.environ.get(
            "BRAIN_MCP_PUBLIC_URL", _DEFAULTS["BRAIN_MCP_PUBLIC_URL"]).strip(),
        mcp_http_host=os.environ.get(
            "BRAIN_MCP_HTTP_HOST", _DEFAULTS["BRAIN_MCP_HTTP_HOST"]),
        mcp_http_port=int(os.environ.get(
            "BRAIN_MCP_HTTP_PORT", _DEFAULTS["BRAIN_MCP_HTTP_PORT"])),
        mcp_oauth_store=Path(os.environ.get(
            "BRAIN_MCP_OAUTH_STORE",
            str(PROJECT_ROOT / "data" / "secrets" / "mcp_oauth.json"))),
        keep_alive=os.environ.get("BRAIN_KEEP_ALIVE", _DEFAULTS["BRAIN_KEEP_ALIVE"]),
        deep_think_max_tokens=int(os.environ.get("BRAIN_DEEP_THINK_MAX_TOKENS", _DEFAULTS["BRAIN_DEEP_THINK_MAX_TOKENS"])),
        min_score=float(os.environ.get("BRAIN_MIN_SCORE", _DEFAULTS["BRAIN_MIN_SCORE"])),
        tts_engine=os.environ.get("BRAIN_TTS_ENGINE", _DEFAULTS["BRAIN_TTS_ENGINE"]),
        stt_engine=os.environ.get("BRAIN_STT_ENGINE", _DEFAULTS["BRAIN_STT_ENGINE"]),
        piper_exe=os.environ.get("BRAIN_PIPER_EXE", _DEFAULTS["BRAIN_PIPER_EXE"]),
        piper_voice=os.environ.get("BRAIN_PIPER_VOICE", _DEFAULTS["BRAIN_PIPER_VOICE"]),
        piper_tamil_voice=os.environ.get("BRAIN_PIPER_TAMIL_VOICE", _DEFAULTS["BRAIN_PIPER_TAMIL_VOICE"]),
        piper_length_scale=float(os.environ.get("BRAIN_PIPER_LENGTH_SCALE", _DEFAULTS["BRAIN_PIPER_LENGTH_SCALE"])),
        piper_sentence_silence=float(os.environ.get("BRAIN_PIPER_SENTENCE_SILENCE", _DEFAULTS["BRAIN_PIPER_SENTENCE_SILENCE"])),
        piper_timeout_seconds=int(os.environ.get("BRAIN_PIPER_TIMEOUT_SECONDS", _DEFAULTS["BRAIN_PIPER_TIMEOUT_SECONDS"])),
        phonon_model=os.environ.get("BRAIN_PHONON_MODEL", _DEFAULTS["BRAIN_PHONON_MODEL"]),
        phonon_voice=os.environ.get("BRAIN_PHONON_VOICE", _DEFAULTS["BRAIN_PHONON_VOICE"]),
        phonon_quant=os.environ.get("BRAIN_PHONON_QUANT", _DEFAULTS["BRAIN_PHONON_QUANT"]),
        hf_token=os.environ.get("BRAIN_HF_TOKEN", _DEFAULTS["BRAIN_HF_TOKEN"]).strip(),
        voice_warmup=os.environ.get(
            "BRAIN_VOICE_WARMUP", _DEFAULTS["BRAIN_VOICE_WARMUP"]
        ).casefold() not in {"off", "0", "false", "no"},
        tts_cache_entries=int(os.environ.get(
            "BRAIN_TTS_CACHE_ENTRIES", _DEFAULTS["BRAIN_TTS_CACHE_ENTRIES"])),
        vosk_model=os.environ.get("BRAIN_VOSK_MODEL", _DEFAULTS["BRAIN_VOSK_MODEL"]),
        vosk_language=os.environ.get("BRAIN_VOSK_LANGUAGE", _DEFAULTS["BRAIN_VOSK_LANGUAGE"]).lower(),
        whisper_model=os.environ.get("BRAIN_WHISPER_MODEL", _DEFAULTS["BRAIN_WHISPER_MODEL"]),
        whisper_device=os.environ.get("BRAIN_WHISPER_DEVICE", _DEFAULTS["BRAIN_WHISPER_DEVICE"]).lower(),
        whisper_compute_type=os.environ.get("BRAIN_WHISPER_COMPUTE_TYPE", _DEFAULTS["BRAIN_WHISPER_COMPUTE_TYPE"]).lower(),
        vad_threshold=float(os.environ.get("BRAIN_VAD_THRESHOLD", _DEFAULTS["BRAIN_VAD_THRESHOLD"])),
        vad_silence_ms=int(os.environ.get("BRAIN_VAD_SILENCE_MS", _DEFAULTS["BRAIN_VAD_SILENCE_MS"])),
        vad_min_speech_ms=int(os.environ.get("BRAIN_VAD_MIN_SPEECH_MS", _DEFAULTS["BRAIN_VAD_MIN_SPEECH_MS"])),
        vad_max_utterance_seconds=int(os.environ.get("BRAIN_VAD_MAX_UTTERANCE_SECONDS", _DEFAULTS["BRAIN_VAD_MAX_UTTERANCE_SECONDS"])),
        mongodb_uri=os.environ.get("BRAIN_MONGODB_URI", _DEFAULTS["BRAIN_MONGODB_URI"]),
        mongodb_database=os.environ.get("BRAIN_MONGODB_DATABASE", _DEFAULTS["BRAIN_MONGODB_DATABASE"]),
        admin_username=os.environ.get("BRAIN_ADMIN_USERNAME", _DEFAULTS["BRAIN_ADMIN_USERNAME"]),
        admin_password=os.environ.get("BRAIN_ADMIN_PASSWORD", _DEFAULTS["BRAIN_ADMIN_PASSWORD"]),
        user_name=os.environ.get("BRAIN_USER_NAME", _DEFAULTS["BRAIN_USER_NAME"]),
        autonomy_level=int(os.environ.get("BRAIN_AUTONOMY_LEVEL", _DEFAULTS["BRAIN_AUTONOMY_LEVEL"])),
        agent_low_risk_tools=tuple(item.strip() for item in os.environ.get(
            "BRAIN_AGENT_LOW_RISK_TOOLS", _DEFAULTS["BRAIN_AGENT_LOW_RISK_TOOLS"]).split(",")
            if item.strip()),
        google_client_id=os.environ.get("BRAIN_GOOGLE_CLIENT_ID", _DEFAULTS["BRAIN_GOOGLE_CLIENT_ID"]),
        google_client_secret=os.environ.get("BRAIN_GOOGLE_CLIENT_SECRET", _DEFAULTS["BRAIN_GOOGLE_CLIENT_SECRET"]),
        google_oauth_redirect=os.environ.get("BRAIN_GOOGLE_OAUTH_REDIRECT", _DEFAULTS["BRAIN_GOOGLE_OAUTH_REDIRECT"]),
        news_api_key=os.environ.get("BRAIN_NEWS_API_KEY", _DEFAULTS["BRAIN_NEWS_API_KEY"]),
        news_country=os.environ.get("BRAIN_NEWS_COUNTRY", _DEFAULTS["BRAIN_NEWS_COUNTRY"]),
        web_search_provider=web_search_provider,
        brave_search_api_key=os.environ.get("BRAIN_BRAVE_SEARCH_API_KEY", _DEFAULTS["BRAIN_BRAVE_SEARCH_API_KEY"]),
        tavily_api_key=os.environ.get("BRAIN_TAVILY_API_KEY", _DEFAULTS["BRAIN_TAVILY_API_KEY"]),
        whatsapp_default_phone=os.environ.get("BRAIN_WHATSAPP_DEFAULT_PHONE", _DEFAULTS["BRAIN_WHATSAPP_DEFAULT_PHONE"]),
        sentinel_enabled=os.environ.get(
            "BRAIN_SENTINEL_ENABLED", _DEFAULTS["BRAIN_SENTINEL_ENABLED"]
        ).strip().casefold() in {"on", "1", "true", "yes"},
        sentinel_retention_days=int(os.environ.get(
            "BRAIN_SENTINEL_RETENTION_DAYS", _DEFAULTS["BRAIN_SENTINEL_RETENTION_DAYS"])),
        sentinel_poll_seconds=int(os.environ.get(
            "BRAIN_SENTINEL_POLL_SECONDS", _DEFAULTS["BRAIN_SENTINEL_POLL_SECONDS"])),
        sentinel_dir=Path(os.environ.get(
            "BRAIN_SENTINEL_DIR", "").strip() or str(PROJECT_ROOT / "data" / "sentinel")),
        sentinel_protected_paths=tuple(
            Path(item.strip()) for item in os.environ.get(
                "BRAIN_SENTINEL_PROTECTED_PATHS",
                _DEFAULTS["BRAIN_SENTINEL_PROTECTED_PATHS"]).split(";")
            if item.strip()),
        sentinel_firewall_rules=os.environ.get(
            "BRAIN_SENTINEL_FIREWALL_RULES",
            _DEFAULTS["BRAIN_SENTINEL_FIREWALL_RULES"]
        ).strip().casefold() in {"on", "1", "true", "yes"},
    )
