# TikTok Setup

TikTok uploads use the **Content Posting API v2** (direct post, not send-to-device).

## 1. Create a TikTok developer app

1. Go to [developers.tiktok.com](https://developers.tiktok.com) → Manage Apps → Create App.
2. Add the **Content Posting API** product.
3. Request scope: `video.publish`.
4. Submit for review (sandbox mode works for testing with your own account).

## 2. Obtain an access token via OAuth 2.0

TikTok uses the Authorization Code flow. Run this one-time to get tokens:

```python
import secrets, webbrowser, urllib.parse, requests

CLIENT_KEY = "your_client_key"
CLIENT_SECRET = "your_client_secret"
REDIRECT_URI = "https://localhost"  # must match app config
SCOPES = "video.publish"
STATE = secrets.token_hex(16)

auth_url = (
    "https://www.tiktok.com/v2/auth/authorize/"
    f"?client_key={CLIENT_KEY}"
    f"&scope={SCOPES}"
    f"&response_type=code"
    f"&redirect_uri={urllib.parse.quote(REDIRECT_URI)}"
    f"&state={STATE}"
)
webbrowser.open(auth_url)

code = input("Paste the 'code' from the redirect URL: ").strip()

resp = requests.post(
    "https://open.tiktokapis.com/v2/oauth/token/",
    data={
        "client_key": CLIENT_KEY,
        "client_secret": CLIENT_SECRET,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": REDIRECT_URI,
    },
)
print(resp.json())  # save access_token and refresh_token
```

## 3. Add to .env

```
TIKTOK_ACCESS_TOKEN=your_access_token
```

## Notes

- Access tokens expire in 24 hours. Refresh using `refresh_token` and the `/v2/oauth/token/` endpoint.
- Videos must be MP4. Max duration: 10 minutes. Max size: 4 GB (uploadinator uses single-chunk for files ≤ 64 MB).
- Title is limited to 150 characters.
