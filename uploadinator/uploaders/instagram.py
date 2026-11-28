import time

import requests

from uploadinator.config import InstagramConfig
from uploadinator.models import VideoMetadata, UploadResult
from uploadinator.uploaders.base import BaseUploader

_GRAPH_BASE = "https://graph.facebook.com/v18.0"
_POLL_INTERVAL_SECONDS = 5
_POLL_MAX_ATTEMPTS = 12


class InstagramUploader(BaseUploader):
    PLATFORM = "instagram"

    def __init__(self, config: InstagramConfig) -> None:
        self.config = config

    @property
    def platform_name(self) -> str:
        return self.PLATFORM

    def _build_caption(self, metadata: VideoMetadata) -> str:
        parts = [metadata.title]
        if metadata.description:
            parts.append(metadata.description)
        if metadata.tags:
            parts.append(" ".join(f"#{t}" for t in metadata.tags))
        return "\n\n".join(parts)

    def upload(self, video_path: str, metadata: VideoMetadata) -> UploadResult:
        try:
            # Step 1: create resumable upload container
            init_resp = requests.post(
                f"{_GRAPH_BASE}/{self.config.user_id}/media",
                params={
                    "media_type": "REELS",
                    "caption": self._build_caption(metadata),
                    "share_to_feed": "true",
                    "upload_type": "resumable",
                    "access_token": self.config.access_token,
                },
            )
            init_resp.raise_for_status()
            init_data = init_resp.json()
            container_id = init_data["id"]
            upload_url = init_data.get("uri")

            if not upload_url:
                return UploadResult(
                    platform=self.PLATFORM,
                    success=False,
                    error="Instagram did not return an upload URI",
                )

            # Step 2: upload the video bytes
            with open(video_path, "rb") as fh:
                file_size = fh.seek(0, 2)
                fh.seek(0)
                upload_resp = requests.post(
                    upload_url,
                    headers={
                        "Authorization": f"OAuth {self.config.access_token}",
                        "offset": "0",
                        "file_size": str(file_size),
                    },
                    data=fh,
                )
            upload_resp.raise_for_status()

            # Step 3: poll until processing finishes
            for _ in range(_POLL_MAX_ATTEMPTS):
                status_resp = requests.get(
                    f"{_GRAPH_BASE}/{container_id}",
                    params={"fields": "status_code", "access_token": self.config.access_token},
                )
                status_resp.raise_for_status()
                status_code = status_resp.json().get("status_code")
                if status_code == "FINISHED":
                    break
                if status_code == "ERROR":
                    return UploadResult(
                        platform=self.PLATFORM,
                        success=False,
                        error="Instagram video processing failed",
                    )
                time.sleep(_POLL_INTERVAL_SECONDS)
            else:
                return UploadResult(
                    platform=self.PLATFORM,
                    success=False,
                    error="Timed out waiting for Instagram to process video",
                )

            # Step 4: publish
            pub_resp = requests.post(
                f"{_GRAPH_BASE}/{self.config.user_id}/media_publish",
                params={"creation_id": container_id, "access_token": self.config.access_token},
            )
            pub_resp.raise_for_status()
            media_id = pub_resp.json()["id"]

            return UploadResult(
                platform=self.PLATFORM,
                success=True,
                video_id=media_id,
                url=f"https://www.instagram.com/reel/{media_id}/",
            )
        except requests.HTTPError as exc:
            return UploadResult(
                platform=self.PLATFORM,
                success=False,
                error=f"HTTP {exc.response.status_code}: {exc.response.text}",
            )
        except Exception as exc:
            return UploadResult(platform=self.PLATFORM, success=False, error=str(exc))
