"""Shared project configuration, paths and environment settings."""

from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def find_project_root(markers: tuple[str, ...] = ("pyproject.toml", "data")) -> Path:
    """Find the workspace root without relying on fixed parent indexes."""
    current = Path(__file__).resolve().parent

    for parent in (current, *current.parents):
        if all((parent / marker).exists() for marker in markers):
            return parent

    return Path.cwd()


PROJECT_ROOT = find_project_root()


class BaseProjectSettings(BaseSettings):
    """Common environment loading and project-relative diagnostic serialization."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    def project_relative_path(self, path: Path) -> str:
        """Return a project-relative path, preserving paths outside the workspace."""
        project_root = getattr(self, "project_root", PROJECT_ROOT)
        try:
            return str(path.relative_to(project_root))
        except ValueError:
            return str(path)

    def model_dump(self, **kwargs: Any) -> dict[str, Any]:
        """Render absolute workspace paths relative to the project for clean logging."""
        dump = super().model_dump(**kwargs)

        for key, value in dump.items():
            path = getattr(self, key, None)
            if isinstance(path, Path) and path.is_absolute() and isinstance(value, (Path, str)):
                dump[key] = self.project_relative_path(path)

        return dump


class LoggingConfig(BaseModel):
    """Console and optional rotating-file logging configuration."""

    level: str = Field(default="INFO", description="Minimum logging level.")
    console_enabled: bool = Field(default=True, description="Enable console logging.")
    file_enabled: bool = Field(default=False, description="Enable project-local file logging.")
    file_name: str = Field(default="morbitype.log", description="Log filename.")
    max_bytes: int = Field(default=2 * 1024 * 1024, gt=0, description="Maximum bytes per log file.")
    backup_count: int = Field(default=5, ge=0, description="Number of rotated log files to retain.")


class WHOICDAPIConfig(BaseModel):
    """Optional credentials for WHO ICD API enrichment."""

    client_id: str | None = Field(default=None, description="WHO ICD API client ID.")
    client_secret: SecretStr | None = Field(default=None, description="WHO ICD API client secret.")


class GroqSettings(BaseModel):
    """Optional provider credentials for development experiments."""

    api_keys: list[SecretStr] = Field(default_factory=list, repr=False, description="Keys available for rotation.")


class CommonSettings(BaseProjectSettings):
    """Shared configuration used by the dataset, model and inference modules."""

    # Project identity
    project_name: str = Field(default="morbitype", description="Project name for logging and other purposes.")
    project_root: Path = Field(default=PROJECT_ROOT, description="Workspace root.")

    # Data and generated artifacts
    data_dir: Path = Field(default_factory=lambda fields: fields["project_root"] / "data")
    raw_data_dir: Path = Field(default_factory=lambda fields: fields["data_dir"] / "raw")
    processed_data_dir: Path = Field(default_factory=lambda fields: fields["data_dir"] / "processed")
    embeddings_dir: Path = Field(default_factory=lambda fields: fields["data_dir"] / "embeddings")

    artifacts_dir: Path = Field(default_factory=lambda fields: fields["project_root"] / "artifacts")
    model_dir: Path = Field(default_factory=lambda fields: fields["artifacts_dir"] / "models")

    # Logging
    log_dir: Path = Field(default_factory=lambda fields: fields["project_root"] / "logs")
    logging: LoggingConfig = Field(default_factory=LoggingConfig)

    # External services
    who_icd_api: WHOICDAPIConfig = Field(default_factory=WHOICDAPIConfig)
    groq: GroqSettings = Field(default_factory=GroqSettings)

    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None

    def initialize_paths(self) -> None:
        """Create configured workspace directories explicitly at startup."""
        for directory in (
            self.data_dir,
            self.raw_data_dir,
            self.processed_data_dir,
            self.embeddings_dir,
            self.artifacts_dir,
            self.model_dir,
            self.log_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> CommonSettings:
    """Load settings on first use without creating directories."""
    return CommonSettings()


if __name__ == "__main__":
    from rich.pretty import pretty_repr

    from morbitype.utils.logger import get_logger

    settings = get_settings()
    settings.initialize_paths()

    logger = get_logger("CommonSettings", settings)
    logger.info("Project root detected: %s", settings.project_root)
    logger.info("--- Loaded settings ---")
    logger.info(
        "%s",
        pretty_repr(
            settings.model_dump(
                mode="json", exclude={"who_icd_api", "groq", "openai_api_key", "anthropic_api_key"}
            )
        ),
    )
    logger.debug("Debug logging enabled")
