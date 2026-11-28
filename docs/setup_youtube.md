# YouTube Setup

## 1. Create a Google Cloud project

1. Go to [console.cloud.google.com](https://console.cloud.google.com) and create a new project.
2. Enable the **YouTube Data API v3**: APIs & Services → Enable APIs → search "YouTube Data API v3".

## 2. Create OAuth 2.0 credentials

1. APIs & Services → Credentials → Create Credentials → **OAuth client ID**.
2. Application type: **Desktop app**.
3. Download the JSON — you need `client_id` and `client_secret` from it.

## 3. Obtain a refresh token

Run the following one-time script to get a refresh token (store it securely):

```python
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
flow = InstalledAppFlow.from_client_secrets_file("client_secret.json", SCOPES)
creds = flow.run_local_server(port=0)
print("Refresh token:", creds.refresh_token)
```

## 4. Add to .env

```
YOUTUBE_CLIENT_ID=your_client_id
YOUTUBE_CLIENT_SECRET=your_client_secret
YOUTUBE_REFRESH_TOKEN=your_refresh_token
```

## Notes

- Videos uploaded with a title containing "#Shorts" or with a 9:16 aspect ratio and ≤ 60 s duration are automatically promoted as Shorts.
- Quota: the YouTube Data API has a default quota of 10,000 units/day. A video upload costs ~1,600 units.
