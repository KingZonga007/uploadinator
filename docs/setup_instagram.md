# Instagram Setup

Instagram Reels are published via the **Meta Graph API**. You need a **professional account** (Creator or Business) connected to a Facebook Page.

## 1. Create a Meta developer app

1. Go to [developers.facebook.com](https://developers.facebook.com) → My Apps → Create App.
2. Choose **Business** type.
3. Add the product **Instagram Graph API**.

## 2. Get a long-lived User Access Token

1. Use the [Graph API Explorer](https://developers.facebook.com/tools/explorer/) to generate a token with scopes:
   - `instagram_basic`
   - `instagram_content_publish`
   - `pages_read_engagement`
2. Exchange for a **long-lived token** (valid 60 days):

```bash
curl "https://graph.facebook.com/oauth/access_token \
  ?grant_type=fb_exchange_token \
  &client_id=YOUR_APP_ID \
  &client_secret=YOUR_APP_SECRET \
  &fb_exchange_token=SHORT_LIVED_TOKEN"
```

3. For production, set up a recurring token refresh or use a System User token.

## 3. Get your Instagram User ID

```bash
curl "https://graph.facebook.com/v18.0/me/accounts?access_token=YOUR_TOKEN"
# Use the connected Instagram account's id
curl "https://graph.facebook.com/v18.0/PAGE_ID?fields=instagram_business_account&access_token=YOUR_TOKEN"
```

## 4. Add to .env

```
INSTAGRAM_ACCESS_TOKEN=your_long_lived_access_token
INSTAGRAM_USER_ID=your_instagram_user_id
```

## Notes

- Reels must be MP4 (H.264 video, AAC audio). Duration: 3 – 90 seconds.
- This integration uses the **resumable upload** API so no public video URL is needed.
