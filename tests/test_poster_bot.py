import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import copywriter
import post as app
import poster
import publish

BRAND = copywriter.load_brand()
BANK = copywriter.load_bank()
PAGE = BRAND["facebook_page_id"]


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    for k in ("DEEPSEEK_API_KEY", "DEEP_SEEK_KEY", "OPENAI_API_KEY", "GITHUB_STEP_SUMMARY",
              "FB_PAGE_ACCESS_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(publish.time, "sleep", lambda s: None)


class Reply:
    def __init__(self, data, status=200):
        self.data, self.status_code, self.text = data, status, json.dumps(data)

    def json(self):
        return self.data


# --- copy ---------------------------------------------------------------

@pytest.mark.parametrize("item", BANK, ids=lambda p: p["headline"])
def test_every_finished_post_is_valid_and_fits(item):
    copywriter.check_post(item, BRAND)
    jpeg = poster.render(item, BRAND)
    assert jpeg[:2] == b"\xff\xd8"  # Instagram only takes JPEG
    assert len(jpeg) < 8_000_000


@pytest.mark.parametrize("change, reason", [
    ({"headline": "Best bot.", "highlight": "bot."}, "not Mongolian"),
    ({"headline": "Їнэ хэд вэ?", "highlight": "хэд"}, "non-Mongolian letter"),
    ({"caption": "Долоо хоногт 20 цаг хэмнэнэ. " * 4, "generated": True}, "real fact"),
    ({"caption": "Борлуулалт 30% өснө. " * 5}, "percentage"),
    ({"highlight": "өөр үг"}, "highlight"),
    ({"messages": []}, "missing"),
])
def test_bad_copy_is_rejected(change, reason):
    with pytest.raises(copywriter.CopyError, match=reason):
        copywriter.check_post({**BANK[0], **change}, BRAND)


@pytest.mark.parametrize("answer", ["not json", '{"headline": 5}', "[]", "null"])
def test_bad_ai_answer_falls_back_to_finished_post(monkeypatch, answer):
    monkeypatch.setenv("DEEP_SEEK_KEY", "k")
    monkeypatch.setenv("AI_COPY", "on")
    monkeypatch.setattr(copywriter.requests, "post", lambda *a, **k: Reply(
        {"choices": [{"message": {"content": answer}}]}))
    assert next(copywriter.candidates(1, BRAND)) == BANK[1]


def test_ai_copy_is_off_by_default(monkeypatch):
    monkeypatch.setenv("DEEP_SEEK_KEY", "k")
    monkeypatch.setattr(copywriter, "_ask", lambda m: pytest.fail("AI called"))
    assert [next(copywriter.candidates(n, BRAND)) for n in range(len(BANK))] == BANK


def test_text_that_cannot_fit_is_refused():
    long = {**BANK[2], "left": ["Урт өгүүлбэр " * 20] * 3}
    with pytest.raises(poster.PosterError):
        poster.render(long, BRAND)


# --- publishing ---------------------------------------------------------

def graph(monkeypatch, routes):
    calls = []

    def fake(method, url, **kw):
        path = url.split("/v25.0/")[1]
        calls.append((method, path))
        assert "access_token" not in json.dumps(kw.get("params") or {}).replace("name,access_token", "")
        reply = routes[(method, path)]
        return reply.pop(0) if isinstance(reply, list) else reply

    monkeypatch.setattr(publish.requests, "request", fake)
    return calls


DEAD = Reply({"error": {"message": "not a confirmed user", "code": 190, "error_subcode": 464}}, 400)


def test_dead_token_stops_before_spending_anything(monkeypatch, capsys):
    monkeypatch.setenv("FB_PAGE_ACCESS_TOKEN", "t")
    graph(monkeypatch, {("GET", "me"): DEAD})
    monkeypatch.setattr(app, "make_poster", lambda *a: pytest.fail("should not run"))
    assert app.main([]) == 1
    assert "get_fb_token.py" in capsys.readouterr().out


def test_preview_works_with_dead_token(monkeypatch):
    monkeypatch.setenv("FB_PAGE_ACCESS_TOKEN", "t")
    calls = graph(monkeypatch, {("GET", "me"): DEAD})
    assert app.main(["--preview"]) == 0
    assert Path("out/poster.jpg").exists() and calls == [("GET", "me")]


def test_user_token_is_swapped_for_page_token(monkeypatch):
    graph(monkeypatch, {("GET", "me"): Reply({"id": "1", "name": "U"}),
                        ("GET", PAGE): [Reply({"name": "P", "access_token": "pt"}),
                                        Reply({"instagram_business_account": {"id": "ig9"}})]})
    assert publish.check_access("ut", BRAND) == publish.Access("pt", PAGE, "P", "ig9")


def test_token_for_another_page_never_posts(monkeypatch):
    graph(monkeypatch, {("GET", "me"): Reply({"id": "999", "name": "Other"}),
                        ("GET", PAGE): Reply({"error": {"message": "no", "code": 100}}, 400)})
    with pytest.raises(publish.TokenError, match="Other"):
        publish.check_access("t", BRAND)


@pytest.mark.parametrize("fb_ok, ig_status, code", [
    (True, "FINISHED", 0), (True, "ERROR", 0), (False, "FINISHED", 0), (False, "ERROR", 1)])
def test_full_run(monkeypatch, fb_ok, ig_status, code):
    monkeypatch.setenv("FB_PAGE_ACCESS_TOKEN", "t")
    fail = Reply({"error": {"message": "x", "code": 200}}, 403)
    calls = graph(monkeypatch, {
        ("GET", "me"): Reply({"id": PAGE, "name": "P"}),
        ("GET", PAGE): Reply({"instagram_business_account": {"id": "ig"}}),
        ("POST", f"{PAGE}/photos"): Reply({"post_id": "f1"}) if fb_ok else fail,
        ("POST", "ig/media"): Reply({"id": "box"}),
        ("GET", "box"): [Reply({"status_code": "IN_PROGRESS"}), Reply({"status_code": ig_status})],
        ("POST", "ig/media_publish"): Reply({"id": "i1"})})
    monkeypatch.setattr(publish, "host_image", lambda jpeg: "https://x/p.jpg")
    assert app.main([]) == code
    assert (("POST", "ig/media_publish") in calls) == (ig_status == "FINISHED")


def test_photo_failure_uses_drawn_layout(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    monkeypatch.setattr(app.requests, "post", lambda *a, **k: Reply({"error": "gone"}, 410))
    assert app.make_poster(0, BRAND)[0] == BANK[0]
