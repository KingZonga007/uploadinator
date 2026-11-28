import os

import pytest

from uploadinator.config import load_config


def test_all_configs_none_when_no_env(tmp_path):
    # Use an explicit empty env file so the real .env on disk is not loaded.
    empty = tmp_path / ".env"
    empty.write_text("")
    config = load_config(str(empty))
    assert config.youtube is None
    assert config.twitter is None
    assert config.instagram is None
    assert config.tiktok is None
    assert config.facebook is None


def test_youtube_config_loaded(monkeypatch):
    monkeypatch.setenv("YOUTUBE_CLIENT_ID", "cid")
    monkeypatch.setenv("YOUTUBE_CLIENT_SECRET", "csec")
    monkeypatch.setenv("YOUTUBE_REFRESH_TOKEN", "rtok")
    config = load_config()
    assert config.youtube is not None
    assert config.youtube.client_id == "cid"
    assert config.youtube.refresh_token == "rtok"


def test_twitter_config_loaded(monkeypatch):
    monkeypatch.setenv("TWITTER_API_KEY", "ak")
    monkeypatch.setenv("TWITTER_API_SECRET", "as")
    monkeypatch.setenv("TWITTER_ACCESS_TOKEN", "at")
    monkeypatch.setenv("TWITTER_ACCESS_TOKEN_SECRET", "ats")
    config = load_config()
    assert config.twitter is not None
    assert config.twitter.api_key == "ak"


def test_partial_youtube_env_returns_none(tmp_path, monkeypatch):
    # Only client_id present — missing secret and token — should not build a config.
    monkeypatch.delenv("YOUTUBE_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("YOUTUBE_REFRESH_TOKEN", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("YOUTUBE_CLIENT_ID=cid\n")
    config = load_config(str(env_file))
    assert config.youtube is None


def test_instagram_config_loaded(monkeypatch):
    monkeypatch.setenv("INSTAGRAM_ACCESS_TOKEN", "igtok")
    monkeypatch.setenv("INSTAGRAM_USER_ID", "12345")
    config = load_config()
    assert config.instagram is not None
    assert config.instagram.user_id == "12345"


def test_tiktok_config_loaded(monkeypatch):
    monkeypatch.setenv("TIKTOK_ACCESS_TOKEN", "tttok")
    config = load_config()
    assert config.tiktok is not None
    assert config.tiktok.access_token == "tttok"


def test_facebook_config_loaded(monkeypatch):
    monkeypatch.setenv("FACEBOOK_ACCESS_TOKEN", "fbtok")
    monkeypatch.setenv("FACEBOOK_PAGE_ID", "pgid")
    config = load_config()
    assert config.facebook is not None
    assert config.facebook.page_id == "pgid"


def test_env_file_loaded(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("TIKTOK_ACCESS_TOKEN=from_file\n")
    config = load_config(str(env_file))
    assert config.tiktok is not None
    assert config.tiktok.access_token == "from_file"
