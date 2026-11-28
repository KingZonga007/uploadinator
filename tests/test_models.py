from uploadinator.models import UploadResult, VideoMetadata


def test_video_metadata_defaults():
    m = VideoMetadata(title="Hello")
    assert m.description == ""
    assert m.tags == []
    assert m.thumbnail_path is None


def test_video_metadata_with_all_fields():
    m = VideoMetadata(title="T", description="D", tags=["a", "b"], thumbnail_path="/tmp/t.jpg")
    assert m.tags == ["a", "b"]
    assert m.thumbnail_path == "/tmp/t.jpg"


def test_upload_result_success():
    r = UploadResult(platform="youtube", success=True, video_id="abc", url="https://yt/abc")
    assert r.success is True
    assert r.error is None


def test_upload_result_failure():
    r = UploadResult(platform="tiktok", success=False, error="rate limited")
    assert r.success is False
    assert r.url is None
    assert r.video_id is None
