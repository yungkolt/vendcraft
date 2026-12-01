import pytest

from vendcraft_worker import handlers
from vendcraft_worker.handlers import PermanentJobError, get_handler, handle_ping


def test_ping_reports_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(handlers, "terraform_version", lambda: "1.13.4")
    monkeypatch.setattr(handlers, "pwsh_version", lambda: "7.5.4")
    monkeypatch.setattr(handlers, "pwsh_module_version", lambda name: f"{name}-v")

    result = handle_ping({})

    assert result["pong"] is True
    assert result["tools"] == {
        "terraform": "1.13.4",
        "pwsh": "7.5.4",
        "pester": "Pester-v",
        "maester": "Maester-v",
    }


def test_missing_tool_is_reported_as_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(handlers.shutil, "which", lambda _name: None)
    assert handlers.terraform_version() is None
    assert handlers.pwsh_version() is None


def test_get_handler_unknown_kind() -> None:
    with pytest.raises(PermanentJobError):
        get_handler("nope")


def test_ping_is_registered() -> None:
    assert get_handler("diagnostics.ping") is handle_ping
