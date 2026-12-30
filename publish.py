"""Facebook + Instagram publishing through the Graph API.

Tokens travel in the Authorization header, never in a URL, so they can't leak
into error messages or logs.
"""

import base64
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import requests

GRAPH = "https://graph.facebook.com/v25.0"


class PublishError(RuntimeError):
    pass


class TokenError(PublishError):
    """The Facebook token can't be used; only the owner can fix this."""


@dataclass
class Access:
    token: str
    page_id: str
    page_name: str
    instagram_id: str


def _graph(method, path, token, **params):
    where = {"params": params} if method == "GET" else {"data": params}
    resp = requests.request(method, f"{GRAPH}/{path}", timeout=90,
                            headers={"Authorization": f"Bearer {token}"}, **where)
    try:
        data = resp.json()
    except ValueError:
        raise PublishError(f"Graph API {resp.status_code}: not JSON") from None
    if resp.status_code != 200 or "error" in data:
        err = data.get("error", {})
        text = f"{err.get('message', data)} (code {err.get('code')}/{err.get('error_subcode')})"
        raise (TokenError if err.get("code") == 190 else PublishError)(text)
    return data


def check_access(token, brand):
    """Confirm the token works for the configured Page and return a Page token."""
    if not token:
        raise TokenError("FB_PAGE_ACCESS_TOKEN secret is empty")
    page_id = brand["facebook_page_id"]
    me = _graph("GET", "me", token, fields="id,name")
    if me.get("id") != page_id:  # a user token: swap it for the Page's own token
        try:
            page = _graph("GET", page_id, token, fields="name,access_token")
        except TokenError:
            raise
        except PublishError as exc:
            page = {"why": str(exc)}
        if not page.get("access_token"):
            raise TokenError(
                f"token belongs to «{me.get('name')}» ({me.get('id')}), which can't post to Page "
                f"{page_id}. If the Page changed, update brand.json. {page.get('why', '')}")
        token = page["access_token"]
        me = {"name": page.get("name")}
    instagram_id = brand.get("instagram_account_id", "")
    try:
        linked = _graph("GET", page_id, token, fields="instagram_business_account")
        instagram_id = linked.get("instagram_business_account", {}).get("id") or instagram_id
    except PublishError as exc:
        print(f"⚠️  Could not look up the linked Instagram account: {exc}")
    return Access(token, page_id, me.get("name") or "", instagram_id)


def host_image(jpeg):
    """Commit the poster to this public repo and return a URL Meta can fetch."""
    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not (gh_token and repo):
        raise PublishError("GITHUB_TOKEN / GITHUB_REPOSITORY missing (set by GitHub Actions)")
    name = f"images/post_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.jpg"
    resp = requests.put(
        f"https://api.github.com/repos/{repo}/contents/{name}",
        headers={"Authorization": f"Bearer {gh_token}", "Accept": "application/vnd.github+json"},
        json={"message": f"Add post image {name}", "content": base64.b64encode(jpeg).decode()},
        timeout=60,
    )
    if resp.status_code not in (200, 201):
        raise PublishError(f"GitHub upload failed ({resp.status_code}): {resp.text[:300]}")
    url = resp.json()["content"]["download_url"]
    for _ in range(12):  # raw URLs can take a few seconds to appear
        if requests.get(url, timeout=30).status_code == 200:
            return url
        time.sleep(5)
    raise PublishError(f"image never became reachable: {url}")


def post_facebook(access, image_url, caption):
    data = _graph("POST", f"{access.page_id}/photos", access.token,
                  url=image_url, message=caption)
    return data.get("post_id") or data["id"]


def post_instagram(access, image_url, caption):
    if not access.instagram_id:
        raise PublishError("no Instagram account is linked to the Page")
    box = _graph("POST", f"{access.instagram_id}/media", access.token,
                 image_url=image_url, caption=caption)["id"]
    for _ in range(30):
        status = _graph("GET", box, access.token, fields="status_code,status")
        if status.get("status_code") == "FINISHED":
            break
        if status.get("status_code") in ("ERROR", "EXPIRED"):
            raise PublishError(f"Instagram rejected the image: {status.get('status')}")
        time.sleep(10)
    else:
        raise PublishError("Instagram was still processing the image after 5 minutes")
    return _graph("POST", f"{access.instagram_id}/media_publish", access.token,
                  creation_id=box)["id"]
