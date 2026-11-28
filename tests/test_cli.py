import json
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from uploadinator.cli import main
from uploadinator.config import Config, FacebookConfig, InstagramConfig, TikTokConfig, TwitterConfig, YouTubeConfig
from uploadinator.models import UploadResult


@pytest.fixture
def runner():
    return CliRunner(mix_stderr=False)


@pytest.fixture
def video_file(tmp_path):
    f = tmp_path / "clip.mp4"
    f.write_bytes(b"fake" * 100)
    return str(f)


def _cfg_youtube() -> Config:
    return Config(youtube=YouTubeConfig("cid", "csec", "rtok"))


def _cfg_twitter() -> Config:
    return Config(twitter=TwitterConfig("ak", "as", "at", "ats"))


def _cfg_tiktok() -> Config:
    return Config(tiktok=TikTokConfig("tttok"))


def _ok(platform: str) -> UploadResult:
    return UploadResult(platform=platform, success=True, url=f"https://{platform}.example/v1", video_id="v1")


def _fail(platform: str) -> UploadResult:
    return UploadResult(platform=platform, success=False, error="API error")


class TestUploadCommand:
    def test_unknown_platform_reports_error(self, runner, video_file):
        with patch("uploadinator.cli.load_config") as mock_cfg:
            mock_cfg.return_value = Config()
            result = runner.invoke(main, ["upload", video_file, "--title", "T", "--platforms", "myspace"])
        assert result.exit_code == 1

    def test_missing_credentials_reports_no_creds_message(self, runner, video_file):
        with patch("uploadinator.cli.load_config") as mock_cfg:
            mock_cfg.return_value = Config()  # all None
            result = runner.invoke(main, ["upload", video_file, "--title", "T", "--platforms", "youtube"])
        assert result.exit_code == 1
        combined = result.output + (result.stderr or "")
        assert "No credentials" in combined

    def test_successful_upload_exits_zero(self, runner, video_file):
        with patch("uploadinator.cli.load_config") as mock_cfg, \
             patch("uploadinator.cli.YouTubeUploader") as MockYT:
            mock_cfg.return_value = _cfg_youtube()
            MockYT.return_value.upload.return_value = _ok("youtube")
            result = runner.invoke(main, ["upload", video_file, "--title", "T", "--platforms", "youtube"])
        assert result.exit_code == 0

    def test_failed_upload_exits_one(self, runner, video_file):
        with patch("uploadinator.cli.load_config") as mock_cfg, \
             patch("uploadinator.cli.YouTubeUploader") as MockYT:
            mock_cfg.return_value = _cfg_youtube()
            MockYT.return_value.upload.return_value = _fail("youtube")
            result = runner.invoke(main, ["upload", video_file, "--title", "T", "--platforms", "youtube"])
        assert result.exit_code == 1

    def test_json_output_format(self, runner, video_file):
        with patch("uploadinator.cli.load_config") as mock_cfg, \
             patch("uploadinator.cli.YouTubeUploader") as MockYT:
            mock_cfg.return_value = _cfg_youtube()
            MockYT.return_value.upload.return_value = _ok("youtube")
            result = runner.invoke(
                main,
                ["upload", video_file, "--title", "T", "--platforms", "youtube", "--output", "json"],
            )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert isinstance(data, list)
        assert data[0]["platform"] == "youtube"
        assert data[0]["success"] is True
        assert data[0]["url"] == "https://youtube.example/v1"

    def test_x_alias_maps_to_twitter(self, runner, video_file):
        with patch("uploadinator.cli.load_config") as mock_cfg, \
             patch("uploadinator.cli.TwitterUploader") as MockTW:
            mock_cfg.return_value = _cfg_twitter()
            MockTW.return_value.upload.return_value = _ok("twitter")
            result = runner.invoke(main, ["upload", video_file, "--title", "T", "--platforms", "x"])
        MockTW.assert_called_once()
        assert result.exit_code == 0

    def test_multiple_platforms_all_succeed(self, runner, video_file):
        cfg = Config(
            youtube=YouTubeConfig("a", "b", "c"),
            tiktok=TikTokConfig("tok"),
        )
        with patch("uploadinator.cli.load_config") as mock_cfg, \
             patch("uploadinator.cli.YouTubeUploader") as MockYT, \
             patch("uploadinator.cli.TikTokUploader") as MockTT:
            mock_cfg.return_value = cfg
            MockYT.return_value.upload.return_value = _ok("youtube")
            MockTT.return_value.upload.return_value = _ok("tiktok")
            result = runner.invoke(
                main,
                ["upload", video_file, "--title", "T", "--platforms", "youtube", "--platforms", "tiktok"],
            )
        assert result.exit_code == 0

    def test_partial_failure_exits_one(self, runner, video_file):
        cfg = Config(
            youtube=YouTubeConfig("a", "b", "c"),
            tiktok=TikTokConfig("tok"),
        )
        with patch("uploadinator.cli.load_config") as mock_cfg, \
             patch("uploadinator.cli.YouTubeUploader") as MockYT, \
             patch("uploadinator.cli.TikTokUploader") as MockTT:
            mock_cfg.return_value = cfg
            MockYT.return_value.upload.return_value = _ok("youtube")
            MockTT.return_value.upload.return_value = _fail("tiktok")
            result = runner.invoke(
                main,
                ["upload", video_file, "--title", "T", "--platforms", "youtube", "--platforms", "tiktok"],
            )
        assert result.exit_code == 1

    def test_text_output_shows_ok_and_fail(self, runner, video_file):
        cfg = Config(
            youtube=YouTubeConfig("a", "b", "c"),
            tiktok=TikTokConfig("tok"),
        )
        with patch("uploadinator.cli.load_config") as mock_cfg, \
             patch("uploadinator.cli.YouTubeUploader") as MockYT, \
             patch("uploadinator.cli.TikTokUploader") as MockTT:
            mock_cfg.return_value = cfg
            MockYT.return_value.upload.return_value = _ok("youtube")
            MockTT.return_value.upload.return_value = _fail("tiktok")
            result = runner.invoke(
                main,
                ["upload", video_file, "--title", "T", "--platforms", "youtube", "--platforms", "tiktok"],
            )
        assert "[OK]" in result.output
        assert "FAIL" in (result.output + (result.stderr or ""))

    def test_env_flag_passed_to_load_config(self, runner, video_file, tmp_path):
        env_file = tmp_path / "custom.env"
        env_file.write_text("TIKTOK_ACCESS_TOKEN=x\n")
        with patch("uploadinator.cli.load_config") as mock_cfg, \
             patch("uploadinator.cli.TikTokUploader") as MockTT:
            mock_cfg.return_value = _cfg_tiktok()
            MockTT.return_value.upload.return_value = _ok("tiktok")
            runner.invoke(
                main,
                ["upload", video_file, "--title", "T", "--platforms", "tiktok", "--env", str(env_file)],
            )
        mock_cfg.assert_called_once_with(str(env_file))
