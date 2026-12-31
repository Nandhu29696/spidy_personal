"""Backend environment configuration (§5.7.1). Loaded once from environment
variables / a git-ignored .env file — never bundled into a client build."""

from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="SPIDY_",
        extra="ignore",
        # A field with an alias (below) can still be set by its own name in code and tests.
        populate_by_name=True,
    )

    # "dev" (local) or "production" (hosted). Production refuses to start with
    # the placeholder JWT secret.
    environment: Literal["dev", "production"] = "dev"

    # What a production server is for (ADR 0053): "family" holds real people's
    # data; "judge_demo" holds synthetic data only. Each has its own startup
    # rules (check_deployment). Not used when environment is "dev".
    deployment: Literal["family", "judge_demo"] = "family"

    # Folder with the entry's Expo web export (index.html), served at "/".
    web_dist: str | None = None

    database_url: str = "postgresql+asyncpg://spidy:spidy@localhost:5432/spidy_dev"
    # The separate sign-in role, spidy_personal_auth (§12.7; ADR 0020). When set,
    # sign-up, login, Google sign-in, refresh, passkey login and the
    # device-signature lookup use this connection, which can read only the
    # identity columns they need. Unset: they use the main connection with the
    # auth flag (ADR 0014).
    auth_database_url: str | None = None
    # The separate worker role, spidy_personal_worker (§12.3 jobs and outbox;
    # ADR 0021). When set, the background worker (inline or `python -m
    # app.worker`) uses this connection, which can reach the job tables and
    # only the household tables the expiry scan reads. Unset: the worker uses
    # the main connection with the worker flag (ADR 0012).
    worker_database_url: str | None = None
    # A connection as the role that owns the household tables: migrations
    # (`alembic upgrade`) and `python -m app.ops.data_key` (ADR 0026) use it.
    # Unset: the main connection. The API and the worker never use it.
    ops_database_url: str | None = None
    # For the web checks' throwaway database only; the app refuses SQLite otherwise.
    allow_sqlite: bool = False

    # Per-user cap on model-backed requests (agent turns + document reads), so a
    # public demo URL cannot exhaust the model quota. 0 disables the cap.
    ai_requests_per_hour: int = 60
    # Signed writes per device per minute (§14.7, Target; ADR 0028). 0 disables the limit.
    signed_writes_per_minute: int = 120
    # Monthly AI allowance per household (or per account before it has one),
    # enforced by the Model Gateway (§7.5, §21.3; ADR 0030). Until plans exist
    # (Phase 3) one allowance applies to everyone: 600 AI actions (the Premium
    # quota, an Assumption) and USD 5.00 of model cost (an Assumption). 0 turns
    # a limit off.
    ai_monthly_actions: int = 600
    ai_monthly_budget_usd: float = 5.0
    # Model cost for the whole server in one Dubai day (ADR 0069), so a public
    # demo has a total cap however many demos are open. 0 = no daily cap.
    ai_daily_budget_usd: float = 0.0

    # The judge demo (ADR 0048): `POST /demo/start` makes a short-lived account
    # with the synthetic family and no sign-in. Off unless SPIDY_DEMO_MODE is set,
    # and only for a deployment that holds no real data. A demo account ends
    # after `demo_hours` and is erased by the next daily purge. Limits: new demos
    # per client address an hour, and demos running at once.
    demo_mode: bool = False
    demo_hours: int = 24
    demo_starts_per_hour: int = 5
    # Sign-in protection (ADR 0059), each per 15 minutes: password, Google and passkey sign-ins and sign-ups
    # from one address; token refreshes from one address; password logins for one account.
    signin_attempts_per_address: int = 30
    refreshes_per_address: int = 120
    login_attempts_per_account: int = 10
    demo_max_running: int = 200

    # SPIDY's natural speaking voice (ADR 0055): replies read by a Gemini TTS model
    # instead of the device's robotic voice. The reply text goes to Google (as chat
    # does); no recording of the person is made or stored. "off" keeps the device voice.
    speech_provider: Literal["off", "gemini"] = "off"
    speech_model: str = "gemini-3.8-flash-lite-tts"
    # Tried once when the first model is refused or fails; empty, or the same as speech_model, for none.
    speech_fallback_model: str = "gemini-3.8-flash-tts"

    # Agent turn limits (ADR 0058). Rounds = model calls that may choose tools; a read-only tool that runs
    # longer than the timeout is stopped and tried once more; the budget caps one whole turn.
    agent_max_rounds: int = 6
    agent_max_tool_calls: int = 12
    agent_tool_timeout_seconds: float = 20.0
    agent_turn_budget_seconds: float = 90.0
    speech_voice: str = "Kore"

    # Pictures SPIDY draws on request (ADR 0070), e.g. "gemini-3.1-flash-lite-image". Empty = off.
    # Google has no free use of these models: the key needs billing (about USD 0.034 a picture).
    image_model: str = ""

    # Live two-way voice (ADR 0056): the person's microphone audio is relayed through
    # this server to Gemini Live and its spoken answer back. The person's voice goes
    # to Google, so it also needs their own "voice" consent; no audio is stored.
    live_voice: Literal["off", "gemini"] = "off"
    live_model: str = "gemini-3.8-live"
    live_voice_name: str = "Kore"
    live_max_seconds: int = Field(default=420, ge=30, le=1800)
    # True only while the Gemini key has no billing (ADR 0071): Google's free use of Live costs nothing, so a
    # call's own tokens are metered at USD 0. Turn it off when billing is turned on, or calls go uncounted.
    live_free_tier: bool = False

    # Email after approval (ADR 0054), to the person's own verified address only.
    # "off": nothing can be added or sent. "mock": nothing leaves the server; the
    # app labels it as a mock. "smtp": a real mailbox. A judge demo allows only
    # "mock" unless SPIDY_EMAIL_IN_DEMO is set.
    # The common EMAIL_* names (as Django uses) work as well as ours; the provider is
    # still chosen only by SPIDY_EMAIL_PROVIDER.
    email_provider: Literal["off", "mock", "smtp"] = "off"
    email_from: str | None = Field(
        default=None, validation_alias=AliasChoices("SPIDY_EMAIL_FROM", "DEFAULT_FROM_EMAIL"))
    smtp_host: str | None = Field(default=None, validation_alias=AliasChoices("SPIDY_SMTP_HOST", "EMAIL_HOST"))
    smtp_port: int = Field(default=587, validation_alias=AliasChoices("SPIDY_SMTP_PORT", "EMAIL_PORT"))
    smtp_username: str | None = Field(
        default=None, validation_alias=AliasChoices("SPIDY_SMTP_USERNAME", "EMAIL_HOST_USER"))
    smtp_password: str | None = Field(
        default=None, validation_alias=AliasChoices("SPIDY_SMTP_PASSWORD", "EMAIL_HOST_PASSWORD"))
    # True: SSL from the start (port 465); False: STARTTLS
    smtp_ssl: bool = Field(default=False, validation_alias=AliasChoices("SPIDY_SMTP_SSL", "EMAIL_USE_SSL"))
    email_in_demo: bool = False
    # Email alerts (ADR 0067): opt-in, to the person's own verified address. Per person a day,
    # and for the whole server an hour, so a public demo can't be used to send lots of mail.
    email_alerts_per_day: int = Field(default=10, ge=0, le=100)
    email_alerts_per_hour_server: int = Field(default=60, ge=0, le=1000)
    # Where the emails tell people to open SPIDY, e.g. https://spidy-personal.sugas-aitech.in
    app_url: str | None = None

    # Embeddings for memory recall (§7.6; ADR 0036). "off": keyword recall
    # only. "azure": Azure OpenAI text-embedding-3-small (UAE North in the
    # blueprint), not yet run against Azure. "mock": a word-hashing MOCK for
    # tests and local checks, never for users. "gemini": Google's Gemini
    # embeddings with GEMINI_API_KEY (ADR 0046); household text leaves for
    # Google, as chat already does.
    embeddings_provider: Literal["off", "azure", "mock", "gemini"] = "off"
    gemini_embeddings_model: str = "gemini-embedding-001"
    gemini_embeddings_dims: int = 768
    azure_openai_endpoint: str | None = None
    azure_openai_api_key: str | None = None
    azure_embeddings_deployment: str = "text-embedding-3-small"
    azure_openai_api_version: str = "2024-10-21"
    embeddings_timeout_seconds: float = 10.0

    # Personal voice (ADR 0025, ADR 0041). Off by default: until the data gate
    # (W59) clears, only synthetic voices may be recorded (D-V2), so it is
    # turned on only for local checks with synthetic audio. The recordings go
    # to `voice_store_dir`, encrypted; it must be outside the repository.
    # "fake" is a MOCK that returns a tone. "selfhosted" (ADR 0051) is the
    # team's own SPIDY Voice server (voice_engine/), which holds one consented
    # speaker's voice and speaks SPIDY's replies to the accounts listed in
    # `voice_engine_users` (comma-separated emails) only.
    voice_enabled: bool = False
    voice_store_dir: str | None = None
    voice_provider: Literal["fake", "selfhosted"] = "fake"
    voice_engine_url: str | None = None      # e.g. https://voice.example.com
    voice_engine_token: str | None = None    # the voice server's VOICE_API_TOKEN
    voice_engine_voice: str | None = None    # voice name on that server
    voice_engine_language: str = "en"
    voice_engine_region: str = "self-hosted"  # where the VPS is, for the record shown to the user
    voice_engine_cross_border: bool = False   # true when the VPS is outside the UAE
    voice_engine_users: str = ""
    voice_engine_timeout_seconds: float = 60.0
    # The voice server's VOICE_ADMIN_TOKEN. Set it to train voices of a consenting
    # speaker from the app (ADR 0052); without it the in-app training is off.
    voice_engine_admin_token: str | None = None
    # ADR 0044: where encrypted objects (voice clips and takes) are kept.
    # `local` uses the folder above; `supabase` a private Supabase Storage
    # bucket over REST with the project's service key. Objects are encrypted
    # before upload, so the store holds ciphertext only.
    # Unset: `supabase` when its URL and key are both set, else `local`.
    # The Supabase names from the project's dashboard work as well as ours.
    object_store: Literal["local", "supabase"] | None = None
    supabase_url: str | None = Field(
        default=None, validation_alias=AliasChoices("SPIDY_SUPABASE_URL", "SUPABASE_URL"))
    supabase_service_key: str | None = Field(
        default=None, validation_alias=AliasChoices("SPIDY_SUPABASE_SERVICE_KEY", "SUPABASE_SECRET_KEY"))
    supabase_bucket: str = Field(
        default="spidy-objects", validation_alias=AliasChoices("SPIDY_SUPABASE_BUCKET", "SUPABASE_S3_BUCKET_NAME"))

    # Comma-separated browser origins allowed to call the API (the Expo web
    # apps when they are not served from this backend), e.g.
    # "http://localhost:8081,https://spidy-personal.example". Empty = same origin only.
    cors_origins: str = ""

    # Background worker (ADR 0012): "off" (run `python -m app.worker` as its own
    # process), or "inline" (a loop inside the web process; for one-service
    # hosting such as Render's free plan, where a web service sleeps when idle
    # and the worker catches up when it wakes).
    worker_mode: Literal["off", "inline"] = "off"
    worker_poll_seconds: float = 30.0
    # Where outbox events go (ADR 0047). "outbox": the worker runs the
    # subscribers itself, as before. "kafka": the worker relays each event to
    # the topic below once Kafka has it, and the notifications service
    # (`python -m app.services.notifications`) consumes it and runs them.
    event_bus: Literal["outbox", "kafka"] = "outbox"
    kafka_bootstrap: str = "localhost:9092"
    kafka_topic: str = "spidy.domain-events"
    kafka_group: str = "spidy-notifications"

    # Passkeys (WebAuthn; ADR 0016). The relying-party id is the site's domain
    # (never an IP address), and every origin the app runs on must be listed:
    # web origins such as "https://spidy-personal.onrender.com", and later the
    # Android app's "android:apk-key-hash:..." origin.
    webauthn_rp_id: str = "localhost"
    webauthn_rp_name: str = "SPIDY Personal"
    webauthn_origins: str = "http://localhost:8081,http://localhost:8001"

    @property
    def webauthn_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.webauthn_origins.split(",") if o.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]
    redis_url: str = "redis://localhost:6379/0"
    # "redis" (required outside a single-process local run) or "memory" (§25.0
    # $0 stack fallback when Docker/Redis isn't installed yet — explicit, not
    # auto-detected, so replay protection never silently weakens).
    nonce_cache_backend: Literal["redis", "memory"] = "redis"
    # Where shared short-lived state lives (ADR 0029): device nonces, rate-limit
    # counters and the live-feed wake-up signal. "redis" for more than one API
    # process; "memory" for one process. Unset follows SPIDY_NONCE_CACHE_BACKEND,
    # so existing deployments keep their behaviour.
    state_backend: Literal["redis", "memory"] | None = None

    @property
    def is_family_server(self) -> bool:
        """A hosted server meant for real people's data: the stricter rules of ADR 0053 apply."""
        return self.environment == "production" and self.deployment == "family"

    @property
    def shared_state_backend(self) -> Literal["redis", "memory"]:
        return self.state_backend or self.nonce_cache_backend

    jwt_secret: str = "change-me-dev-only-not-a-real-secret"
    # Master secret for field-level envelope encryption of DC2 data (ADR 0010).
    # Two keys are derived from it: the key-encryption key that wraps each
    # household's data key, and the HMAC key for exact lookups. Required in
    # production; losing it makes every encrypted field unreadable.
    data_key: str = "dev-only-data-key-not-a-real-secret-0000"
    # Set only while a rotation is under way (ADR 0026): the master secret that
    # was current before. It opens what it wrapped or sealed; it wraps nothing new.
    # Remove it once `python -m app.ops.data_key verify` shows no household on it
    # and 24 hours (the idempotency record lifetime) have passed.
    data_key_previous: str | None = None
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30

    # "dev" accepts any token and proves nothing: for local work and the judge
    # demo. "play_integrity" is not implemented (app/security/integrity.py).
    # A family server starts with neither (check_deployment).
    integrity_verifier: Literal["dev", "play_integrity"] = "dev"

    # Request-signature replay window (§10.6)
    signature_window_seconds: int = 300
    nonce_ttl_seconds: int = 300

    # Unprefixed on purpose — matches the literal example in §5.7.1 (GEMINI_API_KEY,
    # GEMINI_MODEL), not read yet by this scaffold (Gemini integration is dev order step 9).
    gemini_api_key: str | None = Field(default=None, validation_alias="GEMINI_API_KEY")
    gemini_model: str | None = Field(default=None, validation_alias="GEMINI_MODEL")
    # Used when the primary model times out or errors (reliability for live demos).
    gemini_fallback_model: str | None = Field(default=None, validation_alias="GEMINI_FALLBACK_MODEL")
    # Gemini 3 "thinkingLevel" ("low" | "high"); unset = the model's default.
    gemini_thinking_level: str | None = Field(default=None, validation_alias="GEMINI_THINKING_LEVEL")
    # Web search for the News and Scout agents (ADR 0072). Set: Tavily finds the pages and Gemini writes the
    # answer. Empty: Gemini's own Google Search, which needs billing on the Gemini key.
    tavily_api_key: str | None = Field(default=None, validation_alias="TAVILY_API_KEY")
    # Tavily searches this server may make in one Dubai day; the free plan is 1,000 a month. 0 = no limit.
    search_daily_limit: int = Field(default=30, ge=0)
    # A chat answer that takes longer than this is asked of GEMINI_FALLBACK_MODEL too; the first answer is used.
    gemini_first_try_seconds: float = Field(default=2.0, validation_alias="GEMINI_FIRST_TRY_SECONDS")
    gemini_timeout_seconds: float = Field(default=20.0, validation_alias="GEMINI_TIMEOUT_SECONDS")

    # Google Sign-In (§11.2 SPIDY Account — "social login" auth method). This is
    # a separate OAuth client registration from any other integration that might
    # someday use Google/Microsoft APIs on the user's behalf (e.g. a future
    # Calendar/Contacts integration, P1) — do not reuse these credentials for that.
    google_oauth_client_id: str | None = Field(default=None, validation_alias="GOOGLE_OAUTH_CLIENT_ID")
    google_oauth_client_secret: str | None = Field(default=None, validation_alias="GOOGLE_OAUTH_CLIENT_SECRET")
    google_oauth_redirect_uri: str | None = Field(default=None, validation_alias="GOOGLE_OAUTH_REDIRECT_URI")
    # Google Calendar after approval (ADR 0054, step 2): the same OAuth client, and this
    # server's callback, e.g. https://api.example.com/api/v1/calendar/google/callback.
    # Calendar is offered only when the client id, secret and this are all set.
    google_calendar_redirect_uri: str | None = Field(default=None, validation_alias="GOOGLE_CALENDAR_REDIRECT_URI")

    @field_validator("database_url", "auth_database_url", "worker_database_url", "ops_database_url")
    @classmethod
    def _async_driver_url(cls, value: str | None) -> str | None:
        """Accept the plain URLs hosted Postgres providers hand out
        (postgres://... ?sslmode=require) and turn them into asyncpg form."""
        return normalize_database_url(value) if value else None

    @model_validator(mode="after")
    def _postgres_only(self) -> "Settings":
        """The app runs on PostgreSQL only (ADR 0045). A throwaway SQLite file is
        allowed for the web checks, which set SPIDY_ALLOW_SQLITE."""
        urls = (self.database_url, self.auth_database_url, self.worker_database_url, self.ops_database_url)
        if not self.allow_sqlite and any(u and u.startswith("sqlite") for u in urls):
            raise ValueError("SQLite is not supported: set SPIDY_DATABASE_URL to a PostgreSQL URL (ADR 0045)")
        return self


def normalize_database_url(url: str) -> str:
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://"):]
    if not url.startswith("postgresql+asyncpg://"):
        return url
    parts = urlsplit(url)
    query = []
    for key, val in parse_qsl(parts.query):
        if key == "sslmode":
            query.append(("ssl", val))
        elif key == "channel_binding":
            continue  # libpq-only option; asyncpg rejects it
        else:
            query.append((key, val))
    return urlunsplit(parts._replace(query=urlencode(query)))


_PLACEHOLDER_JWT_SECRET = "change-me-dev-only-not-a-real-secret"
_PLACEHOLDER_DATA_KEY = "dev-only-data-key-not-a-real-secret-0000"


def check_production_settings(settings: "Settings") -> None:
    if settings.environment == "production" and (
        settings.jwt_secret == _PLACEHOLDER_JWT_SECRET or len(settings.jwt_secret) < 32
    ):
        raise RuntimeError("SPIDY_JWT_SECRET must be set to a random value of 32+ characters in production")
    if settings.voice_enabled and settings.voice_provider == "selfhosted":
        url = settings.voice_engine_url or ""
        if not (url and settings.voice_engine_token
                and (settings.voice_engine_voice or settings.voice_engine_admin_token)):
            raise RuntimeError("the selfhosted voice provider needs SPIDY_VOICE_ENGINE_URL, "
                               "SPIDY_VOICE_ENGINE_TOKEN and SPIDY_VOICE_ENGINE_VOICE "
                               "(or SPIDY_VOICE_ENGINE_ADMIN_TOKEN, to train voices in the app)")
        if settings.voice_engine_admin_token and settings.voice_engine_admin_token == settings.voice_engine_token:
            raise RuntimeError("SPIDY_VOICE_ENGINE_ADMIN_TOKEN must differ from SPIDY_VOICE_ENGINE_TOKEN")
        from urllib.parse import urlparse

        host = urlparse(url).hostname or ""
        # Plain http only where the traffic stays on this machine: localhost, or a single-label
        # name such as Docker's `voice` service on the same host (deploy/hostinger).
        local = url.startswith("http://") and (host in ("localhost", "127.0.0.1") or (host and "." not in host))
        if settings.environment == "production" and not (url.startswith("https://") or local):
            raise RuntimeError("SPIDY_VOICE_ENGINE_URL must use https:// in production "
                               "(or http:// to a service on the same host, e.g. http://voice:8020)")


def check_deployment(settings: "Settings") -> None:
    """ADR 0053: what a production server must and must not run with, by what it
    is for. Every problem is named at once. The database role is checked when the
    server starts (app/db/role_check.py)."""
    if settings.environment != "production":
        return
    problems: list[str] = []
    if settings.deployment == "family":
        if settings.demo_mode:
            problems.append("SPIDY_DEMO_MODE must be off (if this is the public judge demo, "
                            "set SPIDY_DEPLOYMENT=judge_demo)")
        if settings.integrity_verifier == "dev":
            problems.append("SPIDY_INTEGRITY_VERIFIER=dev accepts any device, so it is not allowed")
        else:
            problems.append("SPIDY_INTEGRITY_VERIFIER=play_integrity is not built yet, "
                            "so this server cannot check devices")
        if settings.shared_state_backend == "memory":
            problems.append("SPIDY_STATE_BACKEND must be redis, not memory")
        if settings.voice_enabled:
            problems.append("SPIDY_VOICE_ENABLED must be off until the voice safety checks pass")
    else:
        if not settings.demo_mode:
            problems.append("SPIDY_DEMO_MODE must be true on a judge demo")
        if settings.voice_enabled:
            problems.append("SPIDY_VOICE_ENABLED must be off on a judge demo")
    if settings.embeddings_provider == "mock":
        problems.append("SPIDY_EMBEDDINGS_PROVIDER=mock is for tests only")
    if settings.email_provider == "mock" and settings.deployment == "family":
        problems.append("SPIDY_EMAIL_PROVIDER=mock is for tests and the judge demo")
    if settings.email_provider == "smtp":
        if settings.deployment == "judge_demo" and not settings.email_in_demo:
            problems.append("SPIDY_EMAIL_PROVIDER=smtp on a judge demo needs SPIDY_EMAIL_IN_DEMO=true "
                            "(anyone can use the demo)")
        if not (settings.smtp_host and settings.email_from):
            problems.append("SPIDY_EMAIL_PROVIDER=smtp needs SPIDY_SMTP_HOST and SPIDY_EMAIL_FROM")
    if problems:
        raise RuntimeError(f"this server cannot start as SPIDY_DEPLOYMENT={settings.deployment}: "
                           + "; ".join(problems))


def check_data_key(settings: "Settings") -> None:
    """ADR 0010: production never encrypts DC2 data under the development placeholder."""
    if settings.environment == "production" and (
        settings.data_key == _PLACEHOLDER_DATA_KEY or len(settings.data_key) < 32
    ):
        raise RuntimeError("SPIDY_DATA_KEY must be set to a random value of 32+ characters in production")
    previous = settings.data_key_previous or None
    if previous is not None and previous == settings.data_key:
        raise RuntimeError("SPIDY_DATA_KEY_PREVIOUS is the same as SPIDY_DATA_KEY: set the new key, or remove the previous one")
    if settings.environment == "production" and previous is not None and (
        previous == _PLACEHOLDER_DATA_KEY or len(previous) < 32
    ):
        raise RuntimeError("SPIDY_DATA_KEY_PREVIOUS must be the earlier production key, not a placeholder or a short value")


@lru_cache
def get_settings() -> Settings:
    return Settings()
