from abc import ABC, abstractmethod

from uploadinator.models import VideoMetadata, UploadResult


class BaseUploader(ABC):
    @property
    @abstractmethod
    def platform_name(self) -> str: ...

    @abstractmethod
    def upload(self, video_path: str, metadata: VideoMetadata) -> UploadResult: ...
