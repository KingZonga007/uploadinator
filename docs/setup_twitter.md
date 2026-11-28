# X / Twitter Setup

## 1. Apply for a developer account

Go to [developer.x.com](https://developer.x.com) and create a project + app. You need **at least Basic** tier to upload videos.

## 2. Enable OAuth 1.0a User Auth

In your app settings → User authentication settings:
- OAuth 1.0a: **enabled**
- App permissions: **Read and Write**
- Type of App: **Web App, Automated App or Bot**

## 3. Generate access tokens

Developer Portal → Your App → Keys and Tokens:
- Copy **API Key** and **API Key Secret**
- Generate **Access Token** and **Access Token Secret** (these are for your own account)

## 4. Add to .env

```
TWITTER_API_KEY=your_api_key
TWITTER_API_SECRET=your_api_key_secret
TWITTER_ACCESS_TOKEN=your_access_token
TWITTER_ACCESS_TOKEN_SECRET=your_access_token_secret
```

## Notes

- Video uploads use the v1.1 media upload endpoint (chunked), which requires OAuth 1.0a.
- Tweet text is published via API v2.
- Tweet text is capped at 280 characters; long titles/descriptions are truncated with `…`.
- Supported video formats: MP4, MOV. Max size: 512 MB. Max duration: 140 s.
