# Facebook Reels Setup

Facebook Reels are published via the **Meta Graph API** to a **Facebook Page** (not a personal profile).

## 1. Create a Meta developer app

1. Go to [developers.facebook.com](https://developers.facebook.com) → My Apps → Create App.
2. Choose **Business** type.
3. Add the **Facebook Login** and **Pages API** products.

## 2. Get a Page Access Token

You need a **Page Access Token** (not a User token) with these permissions:
- `pages_manage_posts`
- `pages_read_engagement`

Steps:
1. Graph API Explorer → select your app → generate a User token with the scopes above.
2. Exchange for a long-lived User token (see Instagram setup for the curl command).
3. Get the Page token:

```bash
curl "https://graph.facebook.com/v18.0/me/accounts?access_token=LONG_LIVED_USER_TOKEN"
# Copy the access_token for the target Page from the response
```

4. To make the Page token permanent (never expire), convert it via the Business Manager System User flow.

## 3. Get your Page ID

The Page ID appears in the `/me/accounts` response above, or in your Page's About section → Page transparency.

## 4. Add to .env

```
FACEBOOK_ACCESS_TOKEN=your_page_access_token
FACEBOOK_PAGE_ID=your_page_id
```

## Notes

- You must be an admin of the Page to publish Reels.
- Reels format: MP4 (H.264/AAC), 9:16 aspect ratio recommended, 3–90 seconds.
- The Graph API version used is v18.0; update `_GRAPH_BASE` in `facebook.py` to upgrade.
