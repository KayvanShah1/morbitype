from data_integration.settings import DataIntegrationSettings

from morbitype.settings import CommonSettings


def test_integration_settings_load_nested_credentials_and_create_artifacts(tmp_path, monkeypatch):
    artifacts_dir = tmp_path / "outputs" / "artifacts"
    env_file = tmp_path / ".env"
    env_file.write_text(
        f'ARTIFACTS_DIR="{artifacts_dir.as_posix()}"\n'
        "WHO_ICD_API__CLIENT_ID=dotenv-client\n"
        "WHO_ICD_API__CLIENT_SECRET=dotenv-secret\n",
        encoding="utf-8",
    )
    for name in ("ARTIFACTS_DIR", "WHO_ICD_API", "WHO_ICD_API__CLIENT_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("WHO_ICD_API__CLIENT_ID", "environment-client")

    settings = DataIntegrationSettings(_env_file=env_file)

    assert artifacts_dir.is_dir()
    assert settings.database_path == artifacts_dir / "icd11.duckdb"
    assert settings.taxonomy_path.name == "mms-2026-01.json"
    assert settings.who_icd_api.client_id == "environment-client"
    assert settings.who_icd_api.client_secret.get_secret_value() == "dotenv-secret"
    assert "dotenv-secret" not in settings.model_dump_json()
    assert "who_icd_api" not in CommonSettings(_env_file=env_file).model_dump()
