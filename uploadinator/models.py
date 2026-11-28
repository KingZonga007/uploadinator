from dataclasses import dataclass, field
from typing import Optional


@dataclass
class VideoMetadata:
    title: str
    description: str = ""
    tags: list[str] = field(default_factory=list)
    thumbnail_path: Optional[str] = None


@dataclass
class UploadResult:
    platform: str
    success: bool
    url: Optional[str] = None
    video_id: Optional[str] = None
    error: Optional[str] = None
