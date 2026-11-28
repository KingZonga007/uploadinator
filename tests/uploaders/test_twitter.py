from unittest.mock import MagicMock, patch

import pytest

from uploadinator.models import VideoMetadata
from uploadinator.uploaders.twitter import TwitterUploader, _MAX_TWEET_CHARS


class TestTwitterUploader:
    def test_platform_name(self, twitter_config):
        assert TwitterUploader(twitter_config).platform_name == "twitter"

    def test_successful_upload_returns_result(self, twitter_config, sample_video, sample_metadata):
        uploader = TwitterUploader(twitter_config)

        mock_media = MagicMock()
        mock_media.media_id_string = "media_abc"

        mock_tweet_response = MagicMock()
        mock_tweet_response.data = {"id": "tweet_123"}

        with patch.object(uploader, "_get_api_v1") as mock_v1, \
             patch.object(uploader, "_get_client_v2") as mock_v2:
            mock_v1.return_value.media_upload.return_value = mock_media
            mock_v2.return_value.create_tweet.return_value = mock_tweet_response

            result = uploader.upload(sample_video, sample_metadata)

        assert result.success is True
        assert result.video_id == "tweet_123"
        assert result.url == "https://x.com/i/web/status/tweet_123"
        assert result.platform == "twitter"

    def test_exception_returns_failure(self, twitter_config, sample_video, sample_metadata):
        uploader = TwitterUploader(twitter_config)
        with patch.object(uploader, "_get_api_v1") as mock_v1:
            mock_v1.side_effect = Exception("auth failed")
            result = uploader.upload(sample_video, sample_metadata)

        assert result.success is False
        assert "auth failed" in result.error

    def test_build_tweet_text_title_only(self, twitter_config):
        uploader = TwitterUploader(twitter_config)
        metadata = VideoMetadata(title="Hello World")
        assert uploader._build_tweet_text(metadata) == "Hello World"

    def test_build_tweet_text_with_description_and_tags(self, twitter_config):
        uploader = TwitterUploader(twitter_config)
        metadata = VideoMetadata(title="Title", description="Desc", tags=["a", "b"])
        text = uploader._build_tweet_text(metadata)
        assert "Title" in text
        assert "Desc" in text
        assert "#a" in text
        assert "#b" in text

    def test_build_tweet_text_truncated_at_280(self, twitter_config):
        uploader = TwitterUploader(twitter_config)
        metadata = VideoMetadata(title="X" * 300)
        text = uploader._build_tweet_text(metadata)
        assert len(text) <= _MAX_TWEET_CHARS

    def test_media_upload_called_with_tweet_video_category(self, twitter_config, sample_video, sample_metadata):
        uploader = TwitterUploader(twitter_config)
        mock_media = MagicMock()
        mock_media.media_id_string = "m1"
        mock_tweet = MagicMock()
        mock_tweet.data = {"id": "t1"}

        with patch.object(uploader, "_get_api_v1") as mock_v1, \
             patch.object(uploader, "_get_client_v2") as mock_v2:
            mock_v1.return_value.media_upload.return_value = mock_media
            mock_v2.return_value.create_tweet.return_value = mock_tweet
            uploader.upload(sample_video, sample_metadata)

        mock_v1.return_value.media_upload.assert_called_once_with(
            sample_video, media_category="tweet_video", chunked=True
        )
