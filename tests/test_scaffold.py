import logging
from uuid import uuid4

from morbitype.settings import CommonSettings
from morbitype.utils.logger import get_logger
from morbitype.utils.operation import OperationLogContext


def test_settings_do_not_create_directories(tmp_path):
    settings = CommonSettings(_env_file=None, project_root=tmp_path)
    assert settings.data_dir == tmp_path / "data"
    assert settings.model_dir == tmp_path / "artifacts" / "models"
    assert settings.log_dir == tmp_path / "logs"
    assert not list(tmp_path.iterdir())


def test_logging_is_opt_in_and_project_local(tmp_path):
    settings = CommonSettings(
        _env_file=None, project_root=tmp_path, logging={"console_enabled": False, "file_enabled": True}
    )
    name = f"test.{uuid4().hex}"
    logger = get_logger(name, settings)
    try:
        logger.info("completed", extra=OperationLogContext("test").completed_extra())
        log = (tmp_path / "logs" / "morbitype.log").read_text(encoding="utf-8")
        assert "operation=test" in log
        assert "duration_ms=" in log
        assert get_logger(name, settings) is logger
    finally:
        for handler in list(logger.handlers):
            handler.close()
            logger.removeHandler(handler)


def test_disabled_logging_does_not_touch_disk(tmp_path):
    settings = CommonSettings(
        _env_file=None, project_root=tmp_path, logging={"console_enabled": False, "file_enabled": False}
    )
    logger = get_logger(f"test.{uuid4().hex}", settings)
    try:
        assert isinstance(logger.handlers[0], logging.NullHandler)
        logger.info("no file")
        assert not list(tmp_path.iterdir())
    finally:
        for handler in list(logger.handlers):
            handler.close()
            logger.removeHandler(handler)
