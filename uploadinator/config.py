import os
from dataclasses import dataclass
from typing import Optional

from dotenv import load_dotenv


@dataclass
class YouTubeConfig:
    client_id: str
    client_secret: str
    refresh_token: str


@dataclass
class TwitterConfig:
    api_key: str
    api_secret: str
    access_token: str
    access_token_secret: str


@dataclass
class InstagramConfig:
    access_token: str
    user_id: str


@dataclass
class TikTokConfig:
    access_token: str


@dataclass
class FacebookConfig:
    access_token: str
    page_id: str


@dataclass
class Config:
    youtube: Optional[YouTubeConfig] = None
    twitter: Optional[TwitterConfig] = None
    instagram: Optional[InstagramConfig] = None
    tiktok: Optional[TikTokConfig] = None
    facebook: Optional[FacebookConfig] = None


def load_config(env_path: Optional[str] = None) -> Config:
    load_dotenv(env_path or ".env", override=env_path is not None)

    youtube = None
    yt_keys = ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")
    if all(os.getenv(k) for k in yt_keys):
        youtube = YouTubeConfig(
            client_id=os.environ["YOUTUBE_CLIENT_ID"],
            client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
            refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        )

    twitter = None
    tw_keys = ("TWITTER_API_KEY", "TWITTER_API_SECRET", "TWITTER_ACCESS_TOKEN", "TWITTER_ACCESS_TOKEN_SECRET")
    if all(os.getenv(k) for k in tw_keys):
        twitter = TwitterConfig(
            api_key=os.environ["TWITTER_API_KEY"],
            api_secret=os.environ["TWITTER_API_SECRET"],
            access_token=os.environ["TWITTER_ACCESS_TOKEN"],
            access_token_secret=os.environ["TWITTER_ACCESS_TOKEN_SECRET"],
        )

    instagram = None
    ig_keys = ("INSTAGRAM_ACCESS_TOKEN", "INSTAGRAM_USER_ID")
    if all(os.getenv(k) for k in ig_keys):
        instagram = InstagramConfig(
            access_token=os.environ["INSTAGRAM_ACCESS_TOKEN"],
            user_id=os.environ["INSTAGRAM_USER_ID"],
        )

    tiktok = None
    if os.getenv("TIKTOK_ACCESS_TOKEN"):
        tiktok = TikTokConfig(access_token=os.environ["TIKTOK_ACCESS_TOKEN"])

    facebook = None
    fb_keys = ("FACEBOOK_ACCESS_TOKEN", "FACEBOOK_PAGE_ID")
    if all(os.getenv(k) for k in fb_keys):
        facebook = FacebookConfig(
            access_token=os.environ["FACEBOOK_ACCESS_TOKEN"],
            page_id=os.environ["FACEBOOK_PAGE_ID"],
        )

    return Config(
        youtube=youtube,
        twitter=twitter,
        instagram=instagram,
        tiktok=tiktok,
        facebook=facebook,
    )
