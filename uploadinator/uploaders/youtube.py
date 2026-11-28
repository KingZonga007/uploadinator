from pathlib import Path

from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from uploadinator.config import YouTubeConfig
from uploadinator.models import VideoMetadata, UploadResult
from uploadinator.uploaders.base import BaseUploader


class YouTubeUploader(BaseUploader):
    PLATFORM = "youtube"

    def __init__(self, config: YouTubeConfig) -> None:
        self.config = config
        self._service = None

    @property
    def platform_name(self) -> str:
        return self.PLATFORM

    def _get_service(self):
        if self._service is None:
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build

            creds = Credentials(
                token=None,
                refresh_token=self.config.refresh_token,
                client_id=self.config.client_id,
                client_secret=self.config.client_secret,
                token_uri="https://oauth2.googleapis.com/token",
            )
            self._service = build("youtube", "v3", credentials=creds)
        return self._service

    def upload(self, video_path: str, metadata: VideoMetadata) -> UploadResult:
        try:
            service = self._get_service()

            body = {
                "snippet": {
                    "title": metadata.title,
                    "description": metadata.description,
                    "tags": metadata.tags,
                    "categoryId": "22",
                },
                "status": {"privacyStatus": "public"},
            }

            request = service.videos().insert(
                part="snippet,status",
                body=body,
                media_body=MediaFileUpload(video_path, chunksize=-1, resumable=True, mimetype="video/*"),
            )
            response = request.execute()
            video_id = response["id"]

            if metadata.thumbnail_path and Path(metadata.thumbnail_path).exists():
                service.thumbnails().set(
                    videoId=video_id,
                    media_body=MediaFileUpload(metadata.thumbnail_path),
                ).execute()

            return UploadResult(
                platform=self.PLATFORM,
                success=True,
                video_id=video_id,
                url=f"https://youtube.com/shorts/{video_id}",
            )
        except HttpError as exc:
            return UploadResult(platform=self.PLATFORM, success=False, error=str(exc))
        except Exception as exc:
            return UploadResult(platform=self.PLATFORM, success=False, error=str(exc))
