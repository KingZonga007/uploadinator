from pathlib import Path

import requests

from uploadinator.config import FacebookConfig
from uploadinator.models import VideoMetadata, UploadResult
from uploadinator.uploaders.base import BaseUploader

_GRAPH_BASE = "https://graph.facebook.com/v18.0"


class FacebookUploader(BaseUploader):
    PLATFORM = "facebook"

    def __init__(self, config: FacebookConfig) -> None:
        self.config = config

    @property
    def platform_name(self) -> str:
        return self.PLATFORM

    def _build_description(self, metadata: VideoMetadata) -> str:
        parts = [metadata.title]
        if metadata.description:
            parts.append(metadata.description)
        if metadata.tags:
            parts.append(" ".join(f"#{t}" for t in metadata.tags))
        return "\n\n".join(parts)

    def upload(self, video_path: str, metadata: VideoMetadata) -> UploadResult:
        try:
            file_size = Path(video_path).stat().st_size
            token = self.config.access_token
            page_id = self.config.page_id

            # Step 1: initialize upload session
            init_resp = requests.post(
                f"{_GRAPH_BASE}/{page_id}/video_reels",
                params={"access_token": token},
                json={"upload_phase": "start", "file_size": file_size},
            )
            init_resp.raise_for_status()
            init_data = init_resp.json()
            video_id = init_data["video_id"]
            upload_url = init_data["upload_url"]

            # Step 2: upload the video bytes
            with open(video_path, "rb") as fh:
                upload_resp = requests.post(
                    upload_url,
                    headers={
                        "Authorization": f"OAuth {token}",
                        "offset": "0",
                        "file_size": str(file_size),
                    },
                    data=fh,
                )
            upload_resp.raise_for_status()

            # Step 3: finish and publish
            finish_resp = requests.post(
                f"{_GRAPH_BASE}/{page_id}/video_reels",
                params={"access_token": token},
                json={
                    "video_id": video_id,
                    "upload_phase": "finish",
                    "video_state": "PUBLISHED",
                    "title": metadata.title,
                    "description": self._build_description(metadata),
                },
            )
            finish_resp.raise_for_status()

            return UploadResult(
                platform=self.PLATFORM,
                success=True,
                video_id=video_id,
                url=f"https://www.facebook.com/reel/{video_id}",
            )
        except requests.HTTPError as exc:
            return UploadResult(
                platform=self.PLATFORM,
                success=False,
                error=f"HTTP {exc.response.status_code}: {exc.response.text}",
            )
        except Exception as exc:
            return UploadResult(platform=self.PLATFORM, success=False, error=str(exc))
