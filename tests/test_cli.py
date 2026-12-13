"""Command-line tests: errors go to stderr with a non-zero exit code, so scripts can detect them."""
import pytest

import cli
from tracker import config


@pytest.fixture(autouse=True)
def empty_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")


@pytest.mark.parametrize("command", ["stats", "summary"])
def test_missing_data_is_an_error(command, capsys):
    with pytest.raises(SystemExit) as info:
        cli.main([command])
    assert info.value.code != 0
    assert "No holdings yet" in capsys.readouterr().err


def test_invalid_ticker_is_an_error(capsys):
    with pytest.raises(SystemExit) as info:
        cli.main(["add", "BAD;TICKER", "1"])
    assert info.value.code != 0
    assert "Invalid ticker" in capsys.readouterr().err


def test_add_then_list(capsys):
    cli.main(["add", "aapl", "10", "--cost", "185.5"])
    cli.main(["holdings"])
    out = capsys.readouterr().out
    assert "Saved AAPL" in out and "185.50" in out
