"""Configuration and paths for knowledge-base builds."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, SecretStr

from morbitype.knowledge import MMS_RELEASE
from morbitype.settings import BaseProjectSettings
from morbitype.settings import settings as common_settings


class WHOICDAPIConfig(BaseModel):
    client_id: str | None = None
    client_secret: SecretStr | None = None


class DataIntegrationSettings(BaseProjectSettings):
    artifacts_dir: Path = Field(default_factory=lambda: common_settings.project_root / "artifacts")
    who_icd_api: WHOICDAPIConfig = Field(default_factory=WHOICDAPIConfig)

    def model_post_init(self, __context: Any, /) -> None:
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)

    @property
    def database_path(self) -> Path:
        return self.artifacts_dir / "icd11.duckdb"

    @property
    def taxonomy_path(self) -> Path:
        return common_settings.data_dir / f"mms-{MMS_RELEASE}.json"
