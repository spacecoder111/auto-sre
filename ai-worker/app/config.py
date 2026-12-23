"""Configuration and multi-provider LLM abstraction for Auto-SRE AI Worker."""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.schemas import PatchProposal


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    control_plane_url: str = Field(default="http://control-plane:8080")
    log_level: str = Field(default="INFO")

    # LLM provider configuration
    llm_provider: str = Field(default="openai")  # openai | anthropic
    llm_model: str = Field(default="gpt-4o")
    openai_api_key: Optional[str] = Field(default=None)
    openai_base_url: Optional[str] = Field(default=None)
    anthropic_api_key: Optional[str] = Field(default=None)
    llm_temperature: float = Field(default=0.0)
    llm_max_tokens: int = Field(default=4096)

    # Agent & sandbox configuration
    max_retries: int = Field(default=3, ge=1, le=10)
    sandbox_image: str = Field(default="auto-sre-sandbox:latest")
    sandbox_timeout_seconds: int = Field(default=30, ge=5, le=300)
    sandbox_mem_limit: str = Field(default="512m")
    sandbox_nano_cpus: int = Field(default=1_000_000_000)
    sandbox_use_local_fallback: bool = Field(default=False)

    # GitHub & workspace configuration
    github_token: Optional[str] = Field(default=None)
    dry_run_pr: bool = Field(default=True)
    auto_sre_workspace_dir: str = Field(default="/tmp/auto-sre-workspaces")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def build_base_chat_model(settings: Optional[Settings] = None) -> Any:
    """Instantiate the configured LangChain chat model (OpenAI, OpenAI-compatible, or Anthropic)."""
    cfg = settings or get_settings()
    provider = cfg.llm_provider.strip().lower()

    if provider == "anthropic":
        if not cfg.anthropic_api_key:
            raise ValueError("ANTHROPIC_API_KEY must be set when LLM_PROVIDER=anthropic")
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=cfg.llm_model,
            api_key=cfg.anthropic_api_key,
            temperature=cfg.llm_temperature,
            max_tokens=cfg.llm_max_tokens,
        )

    if provider == "openai":
        # OpenAI-compatible local endpoints (e.g., Ollama/vLLM) often accept a dummy key.
        api_key = cfg.openai_api_key or ("local-placeholder" if cfg.openai_base_url else None)
        if not api_key:
            raise ValueError(
                "OPENAI_API_KEY must be set when LLM_PROVIDER=openai (or provide OPENAI_BASE_URL for local endpoints)"
            )
        from langchain_openai import ChatOpenAI

        kwargs: dict[str, Any] = {
            "model": cfg.llm_model,
            "api_key": api_key,
            "temperature": cfg.llm_temperature,
            "max_tokens": cfg.llm_max_tokens,
        }
        # Compose may export OPENAI_BASE_URL as an empty string. The SDK
        # treats an empty environment value as an explicit endpoint.
        kwargs["base_url"] = (cfg.openai_base_url or "").strip() or "https://api.openai.com/v1"
        return ChatOpenAI(**kwargs)

    raise ValueError(f"Unsupported LLM_PROVIDER: {cfg.llm_provider!r}. Expected 'openai' or 'anthropic'.")


def build_structured_patch_llm(settings: Optional[Settings] = None) -> Any:
    """Return a runnable configured with .with_structured_output(PatchProposal)."""
    base_model = build_base_chat_model(settings)
    return base_model.with_structured_output(PatchProposal, include_raw=True)
