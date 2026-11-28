import responses as resp_mock
import pytest

from uploadinator.uploaders.instagram import (
    InstagramUploader,
    _GRAPH_BASE,
    _POLL_INTERVAL_SECONDS,
)
from uploadinator.models import VideoMetadata


UPLOAD_URL = "https://upload.instagram.example/resumable/abc"


def _stub_happy_path(user_id: str, container_id: str = "ctr1", media_id: str = "pub1") -> None:
    resp_mock.add(
        resp_mock.POST,
        f"{_GRAPH_BASE}/{user_id}/media",
        json={"id": container_id, "uri": UPLOAD_URL},
        status=200,
    )
    resp_mock.add(resp_mock.POST, UPLOAD_URL, json={}, status=200)
    resp_mock.add(
        resp_mock.GET,
        f"{_GRAPH_BASE}/{container_id}",
        json={"status_code": "FINISHED"},
        status=200,
    )
    resp_mock.add(
        resp_mock.POST,
        f"{_GRAPH_BASE}/{user_id}/media_publish",
        json={"id": media_id},
        status=200,
    )


class TestInstagramUploader:
    def test_platform_name(self, instagram_config):
        assert InstagramUploader(instagram_config).platform_name == "instagram"

    @resp_mock.activate
    def test_successful_upload(self, instagram_config, sample_video, sample_metadata):
        _stub_happy_path(instagram_config.user_id)
        result = InstagramUploader(instagram_config).upload(sample_video, sample_metadata)

        assert result.success is True
        assert result.video_id == "pub1"
        assert result.platform == "instagram"
        assert "instagram.com/reel" in result.url

    @resp_mock.activate
    def test_http_error_on_init_returns_failure(self, instagram_config, sample_video, sample_metadata):
        resp_mock.add(
            resp_mock.POST,
            f"{_GRAPH_BASE}/{instagram_config.user_id}/media",
            json={"error": "unauthorized"},
            status=401,
        )
        result = InstagramUploader(instagram_config).upload(sample_video, sample_metadata)

        assert result.success is False
        assert "401" in result.error

    @resp_mock.activate
    def test_missing_upload_uri_returns_failure(self, instagram_config, sample_video, sample_metadata):
        resp_mock.add(
            resp_mock.POST,
            f"{_GRAPH_BASE}/{instagram_config.user_id}/media",
            json={"id": "ctr1"},  # no "uri" key
            status=200,
        )
        result = InstagramUploader(instagram_config).upload(sample_video, sample_metadata)

        assert result.success is False
        assert "URI" in result.error

    @resp_mock.activate
    def test_processing_error_returns_failure(self, instagram_config, sample_video, sample_metadata):
        resp_mock.add(
            resp_mock.POST,
            f"{_GRAPH_BASE}/{instagram_config.user_id}/media",
            json={"id": "ctr1", "uri": UPLOAD_URL},
            status=200,
        )
        resp_mock.add(resp_mock.POST, UPLOAD_URL, json={}, status=200)
        resp_mock.add(
            resp_mock.GET,
            f"{_GRAPH_BASE}/ctr1",
            json={"status_code": "ERROR"},
            status=200,
        )
        result = InstagramUploader(instagram_config).upload(sample_video, sample_metadata)

        assert result.success is False
        assert "processing failed" in result.error

    def test_build_caption_includes_title_description_hashtags(self, instagram_config):
        uploader = InstagramUploader(instagram_config)
        metadata = VideoMetadata(title="T", description="D", tags=["x", "y"])
        caption = uploader._build_caption(metadata)
        assert "T" in caption
        assert "D" in caption
        assert "#x" in caption
        assert "#y" in caption
