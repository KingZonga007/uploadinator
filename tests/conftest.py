import pytest

from uploadinator.config import (
    FacebookConfig,
    InstagramConfig,
    TikTokConfig,
    TwitterConfig,
    YouTubeConfig,
)
from uploadinator.models import VideoMetadata


@pytest.fixture
def sample_video(tmp_path):
    f = tmp_path / "video.mp4"
    f.write_bytes(b"fake video data" * 512)
    return str(f)


@pytest.fixture
def sample_metadata():
    return VideoMetadata(
        title="Test Reel",
        description="A test description",
        tags=["test", "reel"],
    )


@pytest.fixture
def youtube_config():
    return YouTubeConfig(
        client_id="yt_client_id",
        client_secret="yt_client_secret",
        refresh_token="yt_refresh_token",
    )


@pytest.fixture
def twitter_config():
    return TwitterConfig(
        api_key="tw_api_key",
        api_secret="tw_api_secret",
        access_token="tw_access_token",
        access_token_secret="tw_access_token_secret",
    )


@pytest.fixture
def instagram_config():
    return InstagramConfig(access_token="ig_token", user_id="111222333")


@pytest.fixture
def tiktok_config():
    return TikTokConfig(access_token="tt_token")


@pytest.fixture
def facebook_config():
    return FacebookConfig(access_token="fb_token", page_id="999888777")
