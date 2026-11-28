import json
import sys
from typing import Optional, Tuple

import click

from uploadinator.config import load_config
from uploadinator.models import VideoMetadata, UploadResult
from uploadinator.uploaders.facebook import FacebookUploader
from uploadinator.uploaders.instagram import InstagramUploader
from uploadinator.uploaders.tiktok import TikTokUploader
from uploadinator.uploaders.twitter import TwitterUploader
from uploadinator.uploaders.youtube import YouTubeUploader

_ALL_PLATFORMS = ("youtube", "twitter", "instagram", "tiktok", "facebook")


@click.group()
def main() -> None:
    """Upload short-form videos to social media platforms."""


@main.command()
@click.argument("video_path", type=click.Path(exists=True))
@click.option("--title", required=True, help="Video title")
@click.option("--description", default="", help="Video description")
@click.option("--tags", multiple=True, help="Tags (repeatable: --tags foo --tags bar)")
@click.option("--thumbnail", type=click.Path(), default=None, help="Thumbnail image path")
@click.option(
    "--platforms",
    multiple=True,
    default=_ALL_PLATFORMS,
    show_default=True,
    help="Platforms to upload to (default: all configured)",
)
@click.option(
    "--output",
    type=click.Choice(["text", "json"]),
    default="text",
    show_default=True,
    help="Output format",
)
@click.option("--env", type=click.Path(), default=None, help="Path to .env file")
def upload(
    video_path: str,
    title: str,
    description: str,
    tags: tuple[str, ...],
    thumbnail: Optional[str],
    platforms: Tuple[str, ...],
    output: str,
    env: Optional[str],
) -> None:
    """Upload VIDEO_PATH to one or more social media platforms."""
    # Built inside the function so mocking individual uploader names works in tests.
    platform_registry = {
        "youtube": ("youtube", YouTubeUploader),
        "twitter": ("twitter", TwitterUploader),
        "x": ("twitter", TwitterUploader),
        "instagram": ("instagram", InstagramUploader),
        "tiktok": ("tiktok", TikTokUploader),
        "facebook": ("facebook", FacebookUploader),
    }

    config = load_config(env)
    metadata = VideoMetadata(
        title=title,
        description=description,
        tags=list(tags),
        thumbnail_path=thumbnail,
    )

    results: list[UploadResult] = []

    for platform in platforms:
        key = platform.lower()

        if key not in platform_registry:
            results.append(UploadResult(platform=key, success=False, error=f"Unknown platform: {key}"))
            continue

        config_attr, uploader_cls = platform_registry[key]
        platform_config = getattr(config, config_attr, None)

        if platform_config is None:
            results.append(
                UploadResult(
                    platform=key,
                    success=False,
                    error=f"No credentials configured for '{key}'. See docs/setup_{config_attr}.md",
                )
            )
            continue

        click.echo(f"Uploading to {key}…", err=True)
        result = uploader_cls(platform_config).upload(video_path, metadata)
        results.append(result)

    if output == "json":
        click.echo(
            json.dumps(
                [
                    {
                        "platform": r.platform,
                        "success": r.success,
                        "url": r.url,
                        "video_id": r.video_id,
                        "error": r.error,
                    }
                    for r in results
                ],
                indent=2,
            )
        )
    else:
        for r in results:
            if r.success:
                click.echo(f"[OK]   {r.platform}: {r.url}")
            else:
                click.echo(f"[FAIL] {r.platform}: {r.error}", err=True)

    if any(not r.success for r in results):
        sys.exit(1)


from uploadinator.shorts_cli import shorts, cloud  # noqa: E402

main.add_command(shorts)
main.add_command(cloud)
