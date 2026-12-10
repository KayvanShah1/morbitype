"""Project configuration; importing this module performs no filesystem writes."""

from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def find_project_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").is_file() and (parent / "data").is_dir():
            return parent
    return Path.cwd()


PROJECT_ROOT = find_project_root()


class BaseProjectSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )


class LoggingConfig(BaseModel):
    level: str = "INFO"
    console_enabled: bool = True
    file_enabled: bool = False
    file_name: str = "morbitype.log"
    max_bytes: int = Field(default=2 * 1024 * 1024, gt=0)
    backup_count: int = Field(default=5, ge=0)


class WHOICDAPIConfig(BaseModel):
    client_id: str | None = None
    client_secret: SecretStr | None = None


class GroqSettings(BaseModel):
    api_keys: list[SecretStr] = Field(default_factory=list, repr=False)


class CommonSettings(BaseProjectSettings):
    project_name: str = "morbitype"
    project_root: Path = PROJECT_ROOT
    data_dir: Path = Field(default_factory=lambda fields: fields["project_root"] / "data")
    artifacts_dir: Path = Field(default_factory=lambda fields: fields["project_root"] / "artifacts")
    model_dir: Path = Field(default_factory=lambda fields: fields["artifacts_dir"] / "models")
    log_dir: Path = Field(default_factory=lambda fields: fields["project_root"] / "logs")
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    who_icd_api: WHOICDAPIConfig = Field(default_factory=WHOICDAPIConfig)
    groq: GroqSettings = Field(default_factory=GroqSettings)
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None


@lru_cache(maxsize=1)
def get_settings() -> CommonSettings:
    """Load settings only when requested."""
    return CommonSettings()
