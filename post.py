#!/usr/bin/env python3
"""Social media auto-poster: one finished Mongolian poster per run.

  python post.py             make a poster and publish it to Facebook + Instagram
  python post.py --preview   make a poster in out/ and publish nothing

Order matters: the Facebook token is checked first, so a run that can't post
stops at once, with a clear reason and without spending any AI credit.
"""

import argparse
import base64
import os
import sys
from pathlib import Path

import requests

import publish
from copywriter import candidates, full_caption, load_brand
from poster import PosterError, render

OUT = Path("out")
TOKEN_HELP = """\
**Facebook is rejecting the login token, so nothing can be posted.** Code can't fix this.

1. Log in at facebook.com with the account that manages the Page and clear anything it asks you to confirm.
2. Follow the steps at the top of `get_fb_token.py` to make a new Page token.
3. Save it as the `FB_PAGE_ACCESS_TOKEN` secret (Settings → Secrets and variables → Actions).

If that account or Page is gone, put the new Page's ID in `brand.json` too."""


def summary(text):
    print(text)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text + "\n\n")


def make_photo(scene):
    """Optional background picture from OpenAI. Returns None if unavailable."""
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not (key and scene):
        return None
    prompt = (
        f"Editorial photograph: {scene}. Natural light, realistic, calm, premium advertising "
        "photography, deep navy shadows. Main subject in the lower half; the upper half is dark, "
        "empty and out of focus. No text, letters, numbers, logos, interface or watermark anywhere."
    )
    try:
        resp = requests.post(
            "https://api.openai.com/v1/images/generations",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": os.environ.get("OPENAI_IMAGE_MODEL") or "gpt-image-2.6-sunburst",
                  "prompt": prompt, "size": "1024x1536", "quality": "high",
                  "output_format": "jpeg"},
            timeout=300,
        )
        if resp.status_code != 200:
            print(f"⚠️  No photo ({resp.status_code}): {resp.text[:200]}. Using the drawn layout.")
            return None
        return base64.b64decode(resp.json()["data"][0]["b64_json"])
    except (requests.RequestException, KeyError, ValueError) as exc:
        print(f"⚠️  No photo: {exc}. Using the drawn layout.")
        return None


def make_poster(run_number, brand):
    for post in candidates(run_number, brand):
        photo = make_photo(post.get("scene"))
        for picture in ([photo, None] if photo else [None]):
            try:
                return post, render(post, brand, picture)
            except PosterError as exc:
                print(f"ℹ️  «{post['headline']}» skipped: {exc}")
    raise PosterError("no post in bank.json could be rendered")


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true", help="publish nothing")
    preview = parser.parse_args(argv).preview
    brand = load_brand()

    access = None
    try:
        access = publish.check_access(os.environ.get("FB_PAGE_ACCESS_TOKEN", "").strip(), brand)
        print(f"🔑 Facebook token OK for «{access.page_name}»")
    except publish.TokenError as exc:
        summary(f"❌ {TOKEN_HELP}\n\nFacebook said: {exc}")
        if not preview:
            return 1
    except (publish.PublishError, requests.RequestException) as exc:
        summary(f"❌ Could not check Facebook access: {exc}")
        if not preview:
            return 1

    post, jpeg = make_poster(int(os.environ.get("GITHUB_RUN_NUMBER") or 0), brand)
    caption = full_caption(post, brand)
    OUT.mkdir(exist_ok=True)
    (OUT / "poster.jpg").write_bytes(jpeg)
    (OUT / "caption.txt").write_text(caption, encoding="utf-8")
    source = "DeepSeek" if post.get("generated") else "bank.json"
    summary(f"### {post['headline']}\n\nCopy: {source}, layout: {post['layout']}\n\n{caption}")
    if preview:
        summary("👀 Preview only, nothing was posted. The poster is in this run's artifact.")
        return 0

    try:
        url = publish.host_image(jpeg)
    except (publish.PublishError, requests.RequestException) as exc:
        summary(f"❌ Image hosting failed: {exc}")
        return 1

    posted = 0
    for name, send in (("Facebook", publish.post_facebook), ("Instagram", publish.post_instagram)):
        try:
            summary(f"✅ {name}: {send(access, url, caption)}")
            posted += 1
        except (publish.PublishError, requests.RequestException, KeyError) as exc:
            summary(f"❌ {name}: {exc}")
            print(f"::warning title={name} post failed::{str(exc).splitlines()[0]}")
    return 0 if posted else 1  # one platform failing is a warning, both is an error


if __name__ == "__main__":
    sys.exit(main())
