from uploadinator.config import TwitterConfig
from uploadinator.models import VideoMetadata, UploadResult
from uploadinator.uploaders.base import BaseUploader

_MAX_TWEET_CHARS = 280


class TwitterUploader(BaseUploader):
    PLATFORM = "twitter"

    def __init__(self, config: TwitterConfig) -> None:
        self.config = config

    @property
    def platform_name(self) -> str:
        return self.PLATFORM

    def _build_tweet_text(self, metadata: VideoMetadata) -> str:
        parts = [metadata.title]
        if metadata.description:
            parts.append(metadata.description)
        if metadata.tags:
            parts.append(" ".join(f"#{t}" for t in metadata.tags))
        text = "\n\n".join(parts)
        if len(text) > _MAX_TWEET_CHARS:
            text = text[: _MAX_TWEET_CHARS - 1] + "…"
        return text

    def _get_api_v1(self):
        import tweepy

        auth = tweepy.OAuth1UserHandler(
            self.config.api_key,
            self.config.api_secret,
            self.config.access_token,
            self.config.access_token_secret,
        )
        return tweepy.API(auth)

    def _get_client_v2(self):
        import tweepy

        return tweepy.Client(
            consumer_key=self.config.api_key,
            consumer_secret=self.config.api_secret,
            access_token=self.config.access_token,
            access_token_secret=self.config.access_token_secret,
        )

    def upload(self, video_path: str, metadata: VideoMetadata) -> UploadResult:
        try:
            api = self._get_api_v1()
            media = api.media_upload(video_path, media_category="tweet_video", chunked=True)
            media_id = media.media_id_string

            client = self._get_client_v2()
            response = client.create_tweet(
                text=self._build_tweet_text(metadata),
                media_ids=[media_id],
            )
            tweet_id = response.data["id"]

            return UploadResult(
                platform=self.PLATFORM,
                success=True,
                video_id=tweet_id,
                url=f"https://x.com/i/web/status/{tweet_id}",
            )
        except Exception as exc:
            return UploadResult(platform=self.PLATFORM, success=False, error=str(exc))
