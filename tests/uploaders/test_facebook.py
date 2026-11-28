import responses as resp_mock
import pytest

from uploadinator.uploaders.facebook import FacebookUploader, _GRAPH_BASE
from uploadinator.models import VideoMetadata

_UPLOAD_URL = "https://rupload.facebook.example/video/abc"


def _stub_happy_path(page_id: str, video_id: str = "fb_vid_1") -> None:
    resp_mock.add(
        resp_mock.POST,
        f"{_GRAPH_BASE}/{page_id}/video_reels",
        json={"video_id": video_id, "upload_url": _UPLOAD_URL},
        status=200,
    )
    resp_mock.add(resp_mock.POST, _UPLOAD_URL, json={}, status=200)
    resp_mock.add(
        resp_mock.POST,
        f"{_GRAPH_BASE}/{page_id}/video_reels",
        json={"success": True},
        status=200,
    )


class TestFacebookUploader:
    def test_platform_name(self, facebook_config):
        assert FacebookUploader(facebook_config).platform_name == "facebook"

    @resp_mock.activate
    def test_successful_upload(self, facebook_config, sample_video, sample_metadata):
        _stub_happy_path(facebook_config.page_id)
        result = FacebookUploader(facebook_config).upload(sample_video, sample_metadata)

        assert result.success is True
        assert result.video_id == "fb_vid_1"
        assert result.url == "https://www.facebook.com/reel/fb_vid_1"
        assert result.platform == "facebook"

    @resp_mock.activate
    def test_http_error_on_init_returns_failure(self, facebook_config, sample_video, sample_metadata):
        resp_mock.add(
            resp_mock.POST,
            f"{_GRAPH_BASE}/{facebook_config.page_id}/video_reels",
            json={"error": "invalid token"},
            status=401,
        )
        result = FacebookUploader(facebook_config).upload(sample_video, sample_metadata)

        assert result.success is False
        assert "401" in result.error

    @resp_mock.activate
    def test_http_error_on_finish_returns_failure(self, facebook_config, sample_video, sample_metadata):
        resp_mock.add(
            resp_mock.POST,
            f"{_GRAPH_BASE}/{facebook_config.page_id}/video_reels",
            json={"video_id": "v1", "upload_url": _UPLOAD_URL},
            status=200,
        )
        resp_mock.add(resp_mock.POST, _UPLOAD_URL, json={}, status=200)
        resp_mock.add(
            resp_mock.POST,
            f"{_GRAPH_BASE}/{facebook_config.page_id}/video_reels",
            json={"error": "server error"},
            status=500,
        )
        result = FacebookUploader(facebook_config).upload(sample_video, sample_metadata)

        assert result.success is False
        assert "500" in result.error

    def test_build_description_includes_all_parts(self, facebook_config):
        uploader = FacebookUploader(facebook_config)
        metadata = VideoMetadata(title="T", description="D", tags=["x", "y"])
        desc = uploader._build_description(metadata)
        assert "T" in desc
        assert "D" in desc
        assert "#x" in desc

    @resp_mock.activate
    def test_unexpected_exception_returns_failure(self, facebook_config, sample_video, sample_metadata):
        resp_mock.add(
            resp_mock.POST,
            f"{_GRAPH_BASE}/{facebook_config.page_id}/video_reels",
            body=Exception("connection reset"),
        )
        result = FacebookUploader(facebook_config).upload(sample_video, sample_metadata)

        assert result.success is False
        assert result.error is not None
