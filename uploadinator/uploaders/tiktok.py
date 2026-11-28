import time
from pathlib import Path

import requests

from uploadinator.config import TikTokConfig
from uploadinator.models import VideoMetadata, UploadResult
from uploadinator.uploaders.base import BaseUploader

_API_BASE = "https://open.tiktokapis.com/v2"
_MAX_TITLE_CHARS = 150
_POLL_INTERVAL_SECONDS = 3
_POLL_MAX_ATTEMPTS = 20


class TikTokUploader(BaseUploader):
    PLATFORM = "tiktok"

    def __init__(self, config: TikTokConfig) -> None:
        self.config = config

    @property
    def platform_name(self) -> str:
        return self.PLATFORM

    def upload(self, video_path: str, metadata: VideoMetadata) -> UploadResult:
        try:
            file_size = Path(video_path).stat().st_size
            headers = {"Authorization": f"Bearer {self.config.access_token}"}

            # Step 1: initialize upload
            init_resp = requests.post(
                f"{_API_BASE}/post/publish/video/init/",
                headers=headers,
                json={
                    "post_info": {
                        "title": metadata.title[:_MAX_TITLE_CHARS],
                        "privacy_level": "PUBLIC_TO_EVERYONE",
                        "disable_duet": False,
                        "disable_comment": False,
                        "disable_stitch": False,
                    },
                    "source_info": {
                        "source": "FILE_UPLOAD",
                        "video_size": file_size,
                        "chunk_size": file_size,
                        "total_chunk_count": 1,
                    },
                },
            )
            init_resp.raise_for_status()
            data = init_resp.json()["data"]
            publish_id = data["publish_id"]
            upload_url = data["upload_url"]

            # Step 2: upload the file in one chunk
            with open(video_path, "rb") as fh:
                video_bytes = fh.read()

            upload_resp = requests.put(
                upload_url,
                headers={
                    "Content-Type": "video/mp4",
                    "Content-Range": f"bytes 0-{file_size - 1}/{file_size}",
                    "Content-Length": str(file_size),
                },
                data=video_bytes,
            )
            upload_resp.raise_for_status()

            # Step 3: poll for completion
            for _ in range(_POLL_MAX_ATTEMPTS):
                status_resp = requests.post(
                    f"{_API_BASE}/post/publish/status/fetch/",
                    headers=headers,
                    json={"publish_id": publish_id},
                )
                status_resp.raise_for_status()
                status_data = status_resp.json()["data"]
                status = status_data.get("status")

                if status == "PUBLISH_COMPLETE":
                    post_ids = status_data.get("publicaly_available_post_id", [])
                    video_id = post_ids[0] if post_ids else None
                    return UploadResult(
                        platform=self.PLATFORM,
                        success=True,
                        video_id=publish_id,
                        url=f"https://www.tiktok.com/@me/video/{video_id}" if video_id else None,
                    )
                if status in ("FAILED", "PUBLISH_FAILED"):
                    return UploadResult(
                        platform=self.PLATFORM,
                        success=False,
                        error=f"TikTok publish failed: {status_data}",
                    )
                time.sleep(_POLL_INTERVAL_SECONDS)

            return UploadResult(
                platform=self.PLATFORM,
                success=False,
                error="Timed out waiting for TikTok to process video",
            )
        except requests.HTTPError as exc:
            return UploadResult(
                platform=self.PLATFORM,
                success=False,
                error=f"HTTP {exc.response.status_code}: {exc.response.text}",
            )
        except Exception as exc:
            return UploadResult(platform=self.PLATFORM, success=False, error=str(exc))
