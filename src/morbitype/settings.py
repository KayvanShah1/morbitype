from pathlib import Path

from pydantic import Field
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


class CommonSettings(BaseProjectSettings):
    project_name: str = Field(default="morbitype", description="Project name for logging and other purposes.")
    project_root: Path = PROJECT_ROOT
    log_dir: Path = Field(default=project_root / "logs")
    data_dir: Path = Field(default=project_root / "data", description="Directory for shared data files")
    artifacts_dir: Path = Field(default_factory=lambda fields: fields["project_root"] / "artifacts")
    model_dir: Path = Field(default_factory=lambda fields: fields["artifacts_dir"] / "models" / "multilingual-e5-small")

    logging: LoggingConfig = Field(default_factory=LoggingConfig)


settings = CommonSettings()
