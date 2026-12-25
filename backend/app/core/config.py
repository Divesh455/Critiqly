from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    app_env: str = "development"
    app_name: str = "Critiqly"
    log_level: str = "INFO"
    database_url: str = "postgresql+psycopg://critiqly:change-me@127.0.0.1:5432/critiqly"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_chat_model: str = "qwen2.5-coder:3b"
    ollama_embedding_model: str = "nomic-embed-text"
    embedding_provider: str = "ollama"  # "ollama" | "gemini"
    gemini_embedding_model: str = "gemini-embedding-001"
    llm_provider: str = "auto"  # "auto" | "gemini" | "ollama"
    gemini_api_key: str | None = None
    gemini_chat_model: str = "gemini-2.5-flash"
    embedding_dimension: int = 768
    frontend_origin: str = "http://localhost:5173"
    jwt_secret_key: str
    access_token_expire_minutes: int = Field(30, ge=1, le=1440)
    refresh_token_expire_days: int = Field(7, ge=1, le=90)
    workspace_root: Path = Path("./workspace")
    artifact_root: Path = Path("./artifacts")
    max_repository_file_bytes: int = Field(500_000, ge=1_000)
    max_repository_files: int = Field(2_000, ge=1)
    max_retrieval_chunks: int = Field(8, ge=1, le=30)
    model_timeout_seconds: int = Field(300, ge=10)
    task_timeout_seconds: int = Field(900, ge=30)
    max_patch_revisions: int = Field(2, ge=0, le=5)
    max_patch_files: int = Field(5, ge=1)
    max_patch_lines: int = Field(300, ge=1)
    max_tool_calls: int = Field(5, ge=1, le=12)
    enable_ollama_tool_calling: bool = False
    sandbox_image: str = "critiqly-sandbox:latest"
    sandbox_timeout_seconds: int = Field(120, ge=5, le=600)
    github_client_id: str | None = None
    github_client_secret: str | None = None
    github_redirect_uri: str | None = None
    github_token: str | None = None
    github_mcp_mode: str = "auto"  # "auto" | "official" | "local"
    github_mcp_url: str = "https://api.githubcopilot.com/mcp/"
    deepwiki_mcp_enabled: bool = True
    deepwiki_mcp_url: str = "https://mcp.deepwiki.com/mcp"

    @property
    def using_gemini(self) -> bool:
        mode = self.llm_provider.lower()
        if mode == "gemini":
            return True
        if mode == "ollama":
            return False
        return bool(self.gemini_api_key)

    @property
    def active_chat_model(self) -> str:
        return self.gemini_chat_model if self.using_gemini else self.ollama_chat_model

    @property
    def using_gemini_embeddings(self) -> bool:
        return self.embedding_provider.lower() == "gemini"

    @property
    def github_oauth_enabled(self) -> bool:
        return bool(self.github_client_id and self.github_client_secret)

    @property
    def using_official_github_mcp(self) -> bool:
        mode = self.github_mcp_mode.lower()
        if mode == "official":
            return True
        if mode == "local":
            return False
        return bool(self.github_token)

    @field_validator("jwt_secret_key")
    @classmethod
    def strong_secret(cls, value: str) -> str:
        if len(value) < 32 or value.startswith("replace-"):
            raise ValueError(
                "JWT_SECRET_KEY must be a random value of 32+ characters "
                "(run: python scripts/generate_env.py)"
            )
        return value

    @field_validator("workspace_root", "artifact_root")
    @classmethod
    def absolute(cls, value: Path) -> Path:
        return (value if value.is_absolute() else ROOT / value).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
