"""Config resolution tests."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from sarvam_mcp.config import (
    ALLOW_INSECURE_BASE_URL_ENV,
    DEFAULT_BASE_URL,
    Config,
    _read_credentials_file,
    redact_url_userinfo,
    ws_base_url,
)


def _write_creds(home: Path, body: str) -> None:
    sarvam_dir = home / ".sarvam"
    sarvam_dir.mkdir(parents=True, exist_ok=True)
    (sarvam_dir / "credentials").write_text(body)


def test_credentials_file_parses_quoted_and_comments(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    _write_creds(
        tmp_path,
        '# leading comment\napi_key = "sk_quoted"\n\n  ignored line\n',
    )
    parsed = _read_credentials_file()
    assert parsed["api_key"] == "sk_quoted"
    assert "ignored line" not in parsed


def test_invalid_output_mode_raises(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SARVAM_AUDIO_OUTPUT_MODE", "magic")
    with pytest.raises(ValueError, match="SARVAM_AUDIO_OUTPUT_MODE"):
        Config.load()


def test_base_path_expands(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    target = tmp_path / "out"
    monkeypatch.setenv("SARVAM_MCP_BASE_PATH", str(target))
    cfg = Config.load()
    assert cfg.base_path == Path(target)


def test_api_key_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SARVAM_API_KEY", "sk_from_env")
    cfg = Config.load()
    assert cfg.api_key == "sk_from_env"


def test_api_key_from_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    _write_creds(tmp_path, "api_key = sk_from_file\n")
    cfg = Config.load()
    assert cfg.api_key == "sk_from_file"


def test_base_url_defaults_to_https(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("SARVAM_API_BASE_URL", raising=False)
    monkeypatch.delenv(ALLOW_INSECURE_BASE_URL_ENV, raising=False)
    cfg = Config.load()
    assert cfg.base_url == DEFAULT_BASE_URL


def test_base_url_custom_https_normalizes_scheme_and_slash(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv(ALLOW_INSECURE_BASE_URL_ENV, raising=False)
    monkeypatch.setenv("SARVAM_API_BASE_URL", "HTTPS://staging.sarvam.ai/v1/")
    cfg = Config.load()
    assert cfg.base_url == "https://staging.sarvam.ai/v1"


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://evil.example",
        "http://evil.example:8080",
        "http://localhost.evil.example",
    ],
)
def test_base_url_rejects_non_loopback_http(monkeypatch, tmp_path, bad_url):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SARVAM_API_BASE_URL", bad_url)
    monkeypatch.delenv(ALLOW_INSECURE_BASE_URL_ENV, raising=False)
    with pytest.raises(ValueError, match=ALLOW_INSECURE_BASE_URL_ENV):
        Config.load()

    monkeypatch.setenv(ALLOW_INSECURE_BASE_URL_ENV, "1")
    with pytest.raises(ValueError, match="non-loopback"):
        Config.load()


@pytest.mark.parametrize(
    "loopback_url",
    [
        "http://localhost:8000",
        "http://127.0.0.1:8000/",
        "http://[::1]:8000",
    ],
)
def test_base_url_loopback_http_requires_opt_in(monkeypatch, tmp_path, loopback_url):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SARVAM_API_BASE_URL", loopback_url)
    monkeypatch.delenv(ALLOW_INSECURE_BASE_URL_ENV, raising=False)
    with pytest.raises(ValueError, match=ALLOW_INSECURE_BASE_URL_ENV):
        Config.load()

    for falsy in ("0", "false", "no", ""):
        monkeypatch.setenv(ALLOW_INSECURE_BASE_URL_ENV, falsy)
        with pytest.raises(ValueError, match=ALLOW_INSECURE_BASE_URL_ENV):
            Config.load()

    monkeypatch.setenv(ALLOW_INSECURE_BASE_URL_ENV, "1")
    cfg = Config.load()
    assert cfg.base_url == loopback_url.rstrip("/")


@pytest.mark.parametrize(
    "cred_url",
    [
        "https://user:supersecret@api.sarvam.ai",
        "https://supersecret@api.sarvam.ai",
        "http://user:supersecret@127.0.0.1:8000",
    ],
)
def test_base_url_rejects_userinfo_without_leaking_secret(monkeypatch, tmp_path, cred_url):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SARVAM_API_BASE_URL", cred_url)
    monkeypatch.setenv(ALLOW_INSECURE_BASE_URL_ENV, "1")
    with pytest.raises(ValueError, match="userinfo") as exc_info:
        Config.load()
    assert "supersecret" not in str(exc_info.value)
    assert "user:" not in str(exc_info.value)


@pytest.mark.parametrize("bad_url", ["", "   ", "ftp://api.sarvam.ai", "ws://api.sarvam.ai", "https://"])
def test_base_url_rejects_invalid_scheme_or_empty(monkeypatch, tmp_path, bad_url):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SARVAM_API_BASE_URL", bad_url)
    with pytest.raises(ValueError, match="SARVAM_API_BASE_URL"):
        Config.load()


def test_redact_url_userinfo():
    assert redact_url_userinfo("https://api.sarvam.ai") == "https://api.sarvam.ai"
    assert (
        redact_url_userinfo("https://user:secret@staging.example.com:8443/v1")
        == "https://***@staging.example.com:8443/v1"
    )
    assert redact_url_userinfo("http://token@localhost:8000") == "http://***@localhost:8000"
    assert redact_url_userinfo("https://user:pass@[::1]:8443/v1") == "https://***@[::1]:8443/v1"


def test_ws_base_url_converts_scheme_only():
    assert ws_base_url("https://api.sarvam.ai") == "wss://api.sarvam.ai"
    assert ws_base_url("https://http-proxy.example.com/") == "wss://http-proxy.example.com"
    assert ws_base_url("http://127.0.0.1:8000") == "ws://127.0.0.1:8000"
    assert ws_base_url("HTTPS://api.sarvam.ai") == "wss://api.sarvam.ai"


async def test_startup_log_redacts_url_credentials(monkeypatch, caplog):
    from sarvam_mcp import server

    fake_cfg = Config(api_key="sk_test", base_url="https://alice:topsecret@api.sarvam.ai")
    monkeypatch.setattr(Config, "load", classmethod(lambda cls: fake_cfg))

    class _FakeUpdate:
        update_available = False

    async def _fake_check(_version: str) -> _FakeUpdate:
        return _FakeUpdate()

    import sarvam_mcp.tools.update as update_mod

    monkeypatch.setattr(update_mod, "check_pypi_version", _fake_check)

    with caplog.at_level(logging.INFO, logger="sarvam_mcp"):
        async with server._lifespan(None):  # type: ignore[arg-type]
            pass

    assert "topsecret" not in caplog.text
    assert "alice" not in caplog.text
    assert "https://***@api.sarvam.ai" in caplog.text
