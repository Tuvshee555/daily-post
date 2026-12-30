# daily-post

Makes a finished Mongolian poster and caption and publishes it to a Facebook Page and its linked
Instagram account. Runs on GitHub Actions at about 11:17, 16:17 and 20:17 Ulaanbaatar time.

## Each run

1. Checks the Facebook token. If it is dead the run stops with instructions and spends nothing.
2. Takes the next finished post from `bank.json`. Copy with English words, wrong letters or text that
   doesn't fit is refused. (Set the repository variable `AI_COPY` to `on` to let DeepSeek write every
   other post. It is off because its Mongolian was weaker in live tests.)
3. Renders a 1440×1800 poster in one of four layouts: chat, missed messages, comparison, prices.
4. Commits the image to `images/` (the repo must stay public so Meta can fetch it) and posts it.

## What to edit

| File | What it controls |
|---|---|
| `brand.json` | Name, Page ID, button word, trial offer, prices, hashtags |
| `bank.json` | The finished posts |
| `poster.css` | The look |

## Secrets (Settings → Secrets and variables → Actions)

| Secret | Needed for |
|---|---|
| `FB_PAGE_ACCESS_TOKEN` | Posting. Make one by following the steps at the top of `get_fb_token.py` |
| `DEEPSEEK_API_KEY` or `DEEP_SEEK_KEY` | Only with `AI_COPY` = `on` |
| `OPENAI_API_KEY` | Photo backgrounds on posts that have a `scene`. Optional, paid per image |

## See a poster without posting

**Actions → Social Media Auto-Post → Run workflow** with *Preview only* ticked, then download the
`poster` artifact. Locally: `pip install -r requirements.txt && python post.py --preview` (needs
Google Chrome, or set `CHROME_PATH`). Tests: `pip install pytest && pytest`.
