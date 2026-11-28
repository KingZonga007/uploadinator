import responses as resp_mock
import pytest

from uploadinator.uploaders.tiktok import TikTokUploader, _API_BASE
from uploadinator.models import VideoMetadata

_UPLOAD_URL = "https://upload.tiktok.example/video/abc"


def _stub_happy_path(publish_id: str = "pub1", video_id: str = "vid1") -> None:
    resp_mock.add(
        resp_mock.POST,
        f"{_API_BASE}/post/publish/video/init/",
        json={"data": {"publish_id": publish_id, "upload_url": _UPLOAD_URL}},
        status=200,
    )
    resp_mock.add(resp_mock.PUT, _UPLOAD_URL, json={}, status=200)
    resp_mock.add(
        resp_mock.POST,
        f"{_API_BASE}/post/publish/status/fetch/",
        json={"data": {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [video_id]}},
        status=200,
    )


class TestTikTokUploader:
    def test_platform_name(self, tiktok_config):
        assert TikTokUploader(tiktok_config).platform_name == "tiktok"

    @resp_mock.activate
    def test_successful_upload(self, tiktok_config, sample_video, sample_metadata):
        _stub_happy_path()
        result = TikTokUploader(tiktok_config).upload(sample_video, sample_metadata)

        assert result.success is True
        assert result.video_id == "pub1"
        assert "tiktok.com" in result.url
        assert result.platform == "tiktok"

    @resp_mock.activate
    def test_http_error_on_init_returns_failure(self, tiktok_config, sample_video, sample_metadata):
        resp_mock.add(
            resp_mock.POST,
            f"{_API_BASE}/post/publish/video/init/",
            json={"error": "forbidden"},
            status=403,
        )
        result = TikTokUploader(tiktok_config).upload(sample_video, sample_metadata)

        assert result.success is False
        assert "403" in result.error

    @resp_mock.activate
    def test_publish_failed_status_returns_failure(self, tiktok_config, sample_video, sample_metadata):
        resp_mock.add(
            resp_mock.POST,
            f"{_API_BASE}/post/publish/video/init/",
            json={"data": {"publish_id": "pub1", "upload_url": _UPLOAD_URL}},
            status=200,
        )
        resp_mock.add(resp_mock.PUT, _UPLOAD_URL, json={}, status=200)
        resp_mock.add(
            resp_mock.POST,
            f"{_API_BASE}/post/publish/status/fetch/",
            json={"data": {"status": "FAILED"}},
            status=200,
        )
        result = TikTokUploader(tiktok_config).upload(sample_video, sample_metadata)

        assert result.success is False
        assert "FAILED" in result.error

    @resp_mock.activate
    def test_title_truncated_to_150_chars(self, tiktok_config, sample_video):
        _stub_happy_path()
        metadata = VideoMetadata(title="A" * 200)
        TikTokUploader(tiktok_config).upload(sample_video, metadata)

        sent_body = resp_mock.calls[0].request.body
        import json
        body = json.loads(sent_body)
        assert len(body["post_info"]["title"]) <= 150

    @resp_mock.activate
    def test_no_post_id_in_response_gives_none_url(self, tiktok_config, sample_video, sample_metadata):
        resp_mock.add(
            resp_mock.POST,
            f"{_API_BASE}/post/publish/video/init/",
            json={"data": {"publish_id": "pub1", "upload_url": _UPLOAD_URL}},
            status=200,
        )
        resp_mock.add(resp_mock.PUT, _UPLOAD_URL, json={}, status=200)
        resp_mock.add(
            resp_mock.POST,
            f"{_API_BASE}/post/publish/status/fetch/",
            json={"data": {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": []}},
            status=200,
        )
        result = TikTokUploader(tiktok_config).upload(sample_video, sample_metadata)

        assert result.success is True
        assert result.url is None
