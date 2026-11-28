from unittest.mock import MagicMock, patch

import pytest

from uploadinator.models import VideoMetadata
from uploadinator.uploaders.youtube import YouTubeUploader


class TestYouTubeUploader:
    def test_platform_name(self, youtube_config):
        assert YouTubeUploader(youtube_config).platform_name == "youtube"

    def test_successful_upload_returns_result(self, youtube_config, sample_video, sample_metadata):
        uploader = YouTubeUploader(youtube_config)
        with patch.object(uploader, "_get_service") as mock_svc, \
             patch("uploadinator.uploaders.youtube.MediaFileUpload"):
            mock_svc.return_value.videos.return_value.insert.return_value.execute.return_value = {"id": "vid123"}
            result = uploader.upload(sample_video, sample_metadata)

        assert result.success is True
        assert result.video_id == "vid123"
        assert result.url == "https://youtube.com/shorts/vid123"
        assert result.platform == "youtube"
        assert result.error is None

    def test_http_error_returns_failure(self, youtube_config, sample_video, sample_metadata):
        from googleapiclient.errors import HttpError

        uploader = YouTubeUploader(youtube_config)
        mock_resp = MagicMock()
        mock_resp.status = 403
        with patch.object(uploader, "_get_service") as mock_svc, \
             patch("uploadinator.uploaders.youtube.MediaFileUpload"):
            mock_svc.return_value.videos.return_value.insert.return_value.execute.side_effect = (
                HttpError(mock_resp, b"Forbidden")
            )
            result = uploader.upload(sample_video, sample_metadata)

        assert result.success is False
        assert result.error is not None
        assert result.platform == "youtube"

    def test_unexpected_exception_returns_failure(self, youtube_config, sample_video, sample_metadata):
        uploader = YouTubeUploader(youtube_config)
        with patch.object(uploader, "_get_service") as mock_svc, \
             patch("uploadinator.uploaders.youtube.MediaFileUpload"):
            mock_svc.side_effect = RuntimeError("network down")
            result = uploader.upload(sample_video, sample_metadata)

        assert result.success is False
        assert "network down" in result.error

    def test_thumbnail_uploaded_when_path_provided(self, youtube_config, tmp_path, sample_metadata):
        thumb = tmp_path / "thumb.jpg"
        thumb.write_bytes(b"fake thumb")
        video = tmp_path / "v.mp4"
        video.write_bytes(b"fake video" * 100)
        metadata = VideoMetadata(title="T", thumbnail_path=str(thumb))

        uploader = YouTubeUploader(youtube_config)
        with patch.object(uploader, "_get_service") as mock_svc, \
             patch("uploadinator.uploaders.youtube.MediaFileUpload"):
            mock_svc.return_value.videos.return_value.insert.return_value.execute.return_value = {"id": "vid999"}
            uploader.upload(str(video), metadata)

        mock_svc.return_value.thumbnails.return_value.set.assert_called_once()

    def test_thumbnail_skipped_when_path_missing(self, youtube_config, sample_video):
        metadata = VideoMetadata(title="No thumb", thumbnail_path="/nonexistent/thumb.jpg")
        uploader = YouTubeUploader(youtube_config)
        with patch.object(uploader, "_get_service") as mock_svc, \
             patch("uploadinator.uploaders.youtube.MediaFileUpload"):
            mock_svc.return_value.videos.return_value.insert.return_value.execute.return_value = {"id": "v1"}
            uploader.upload(sample_video, metadata)

        mock_svc.return_value.thumbnails.return_value.set.assert_not_called()
