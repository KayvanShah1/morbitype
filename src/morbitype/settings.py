from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def find_project_root(markers: tuple[str, ...] = (".git", ".env")) -> Path:
    """Find the workspace root without relying on fixed parent indexes."""
    current = Path(__file__).resolve().parent

    for parent in [current, *current.parents]:
        if any((parent / marker).exists() for marker in markers):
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

    def project_relative_path(self, path: Path) -> str:
        """Return a project-relative path, falling back to the original path when external."""
        project_root = getattr(self, "project_root", PROJECT_ROOT)
        try:
            return str(path.relative_to(project_root))
        except ValueError:
            return str(path)

    def model_dump(self, **kwargs):
        """Make absolute workspace paths relative for clean logging."""
        dump = super().model_dump(**kwargs)

        for key, value in dump.items():
            if isinstance(value, Path) and value.is_absolute():
                dump[key] = self.project_relative_path(value)

        return dump


class LoggingConfig(BaseProjectSettings):
    """
    Logging configuration.

    Callers must keep secrets and clinical text out of log records.
    """

    level: str = Field(default="INFO")
    file_enabled: bool = Field(default=True)
    console_enabled: bool = Field(default=True)
    file_name: str = Field(
        default="morbitype.log",
        description="Optional explicit log filename. Defaults to '<project_name>.log' when unset.",
    )
    max_bytes: int = Field(default=2000 * 1024)
    backup_count: int = Field(default=5)


class GroqSettings(BaseModel):
    api_keys: list[SecretStr] = Field(default_factory=list, repr=False)
    base_url: Literal["https://api.groq.com/openai/v1"] = "https://api.groq.com/openai/v1"
    primary_model: Literal["openai/gpt-oss-120b"] = "openai/gpt-oss-120b"


class RankerSettings(BaseProjectSettings):
    model_config = SettingsConfigDict(env_prefix="MORB_RANKER_", extra="ignore")

    openai_api_key: SecretStr | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    anthropic_api_key: SecretStr | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    provider: str = Field(default="auto", pattern="^(auto|openai|anthropic)$")
    budget_usd: float = Field(default=0.90, gt=0, le=0.90)
    timeout_seconds: float = Field(default=10, gt=0, le=10)
    deadline_seconds: float = Field(default=3300, gt=0, le=3300)
    max_input_bytes: int = Field(default=22000, ge=2048, le=22000)
    max_output_tokens: int = Field(default=256, ge=64, le=256)


class CommonSettings(BaseProjectSettings):
    project_name: str = Field(default="morbitype", description="Project name for logging and other purposes.")
    project_root: Path = PROJECT_ROOT
    log_dir: Path = Field(default=project_root / "logs")
    data_dir: Path = Field(default=project_root / "data", description="Directory for shared data files")
    artifacts_dir: Path = Field(default_factory=lambda fields: fields["project_root"] / "artifacts")
    model_dir: Path = Field(default_factory=lambda fields: fields["artifacts_dir"] / "models" / "multilingual-e5-small")

    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    ranker: RankerSettings = Field(default_factory=RankerSettings)
    groq: GroqSettings = Field(default_factory=GroqSettings)


settings = CommonSettings()
