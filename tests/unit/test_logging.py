"""Tests de app.core.logging: en Vercel (sistema de archivos de solo lectura)
solo se escribe a stdout; fuera de Vercel también a logs/app.log."""
import logging

import pytest

import app.core.logging as app_logging
from app.core.config import settings


@pytest.fixture
def empty_root_logger():
    """Root logger without handlers. Emptied inside the test body because
    pytest attaches its capture handlers to the root logger at call time."""
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level

    def empty():
        root.handlers = []
        return root

    yield empty
    for handler in root.handlers:
        if handler not in saved_handlers:
            handler.close()
    root.handlers = saved_handlers
    root.setLevel(saved_level)


def test_on_vercel_logs_only_to_stdout(monkeypatch, tmp_path, empty_root_logger):
    monkeypatch.setattr(settings, "vercel", True)
    monkeypatch.setattr(app_logging, "logs_dir", tmp_path / "logs")

    root = empty_root_logger()
    app_logging.setup_logging()

    assert not any(isinstance(h, logging.FileHandler) for h in root.handlers)
    assert not (tmp_path / "logs").exists()


def test_outside_vercel_also_logs_to_file(monkeypatch, tmp_path, empty_root_logger):
    monkeypatch.setattr(settings, "vercel", False)
    monkeypatch.setattr(app_logging, "logs_dir", tmp_path / "logs")

    root = empty_root_logger()
    app_logging.setup_logging()

    assert any(isinstance(h, logging.FileHandler) for h in root.handlers)
    assert (tmp_path / "logs" / "app.log").exists()
