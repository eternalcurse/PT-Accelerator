"""Never inherit an operator's live hosts path, bootstrap secrets, or binary override."""

import pytest


@pytest.fixture(autouse=True)
def isolate_settings(monkeypatch):
    for key in (
        "PTA_ADMIN_PASSWORD",
        "PTA_ADMIN_PASSWORD_FILE",
        "HOSTS_PATH",
        "PTA_CONFIG_DIR",
        "PTA_LOG_DIR",
        "PTA_ALLOW_LAN_SOURCES",
        "CFST_BIN",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("TZ", "Asia/Shanghai")
