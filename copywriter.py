"""Chooses what each run posts, and keeps every word in Mongolian.

bank.json holds finished, hand-written posts and is used by default, because in
live tests DeepSeek's Mongolian was clearly weaker. With AI_COPY=on, every
other run DeepSeek writes a new post on the topic and proofreads it; whatever
breaks check_post() is dropped and the finished post is used instead.
"""

import json
import os
import re
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
LAYOUT_KEYS = {
    "chat": ("shop", "chat"),
    "missed": ("messages", "sub"),
    "compare": ("left_title", "right_title", "left", "right"),
    "price": ("sub",),
}
CHAT_KEYS = ("time", "q1", "a1", "product", "detail", "price", "q2", "a2")


class CopyError(ValueError):
    pass


def load_brand():
    return json.loads((ROOT / "brand.json").read_text(encoding="utf-8"))


def load_bank():
    return json.loads((ROOT / "bank.json").read_text(encoding="utf-8"))


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def _numbers(text):
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*", text)}


def check_post(post, brand):
    """Raise CopyError unless the post is complete, short, Mongolian and honest."""
    kind = post.get("layout")
    if kind not in LAYOUT_KEYS:
        raise CopyError(f"unknown layout {kind!r}")
    for key in ("headline", "highlight", "caption") + LAYOUT_KEYS[kind]:
        if not post.get(key):
            raise CopyError(f"missing {key}")
    for key in ("headline", "highlight", "caption", "sub", "shop", "left_title", "right_title"):
        if key in post and not isinstance(post[key], str):
            raise CopyError(f"{key} must be text")

    if post["highlight"] not in post["headline"]:
        raise CopyError("highlight is not part of the headline")
    if len(post["headline"]) > 48:
        raise CopyError("headline too long")
    if not 60 <= len(post["caption"]) <= 700:
        raise CopyError("caption length")
    if "#" in post["caption"]:
        raise CopyError("hashtags are added automatically")
    if kind == "chat":
        if not isinstance(post["chat"], dict) or not all(post["chat"].get(k) for k in CHAT_KEYS):
            raise CopyError("incomplete chat")
    if kind == "missed":
        ok = isinstance(post["messages"], list) and len(post["messages"]) == 3
        if not ok or not all(isinstance(m, dict) and m.get("time") and m.get("text")
                             for m in post["messages"]):
            raise CopyError("needs exactly 3 messages")
    if kind == "compare":
        if any(not isinstance(post[s], list) or len(post[s]) != 3 for s in ("left", "right")):
            raise CopyError("needs 3 rows on each side")

    visible = {k: v for k, v in post.items() if k not in ("layout", "scene", "topic")}
    for text in _strings(visible):
        if re.search(r"[A-Za-z]", text.replace(brand["name"], "")):
            raise CopyError(f"not Mongolian: {text!r}")
        if re.search(r"[^\W\d_а-яА-ЯёЁөӨүҮ]", text.replace(brand["name"], "")):
            raise CopyError(f"non-Mongolian letter: {text!r}")

    # Invented statistics are the classic AI mistake ("saves 20 hours a week").
    facts = _numbers(json.dumps([brand["plans"], brand["trial"]], ensure_ascii=False)) | {"24", "7"}
    claims = " ".join([post["caption"], post.get("sub", "")])
    if "%" in claims or "хувь" in claims:
        raise CopyError("made-up percentage")
    if kind != "chat" and post.get("generated") and _numbers(claims + post["headline"]) - facts:
        raise CopyError("number that is not a real fact")
    if kind == "chat" and post.get("generated") and _numbers(claims) - facts:
        raise CopyError("number that is not a real fact")
    return post


SYSTEM = """Чи бол Монголын шилдэг сурталчилгааны зохиолч, хянагч. Зөвхөн төрөлх монгол хүн шиг, \
энгийн, богино, зөв бичгийн дүрэмд нийцсэн кирилл монголоор бичнэ.

Бүтээгдэхүүн: {name} нь онлайн дэлгүүрт ирсэн Мессенжер, Инстаграмын мессежид автоматаар \
хариулдаг бот. Бусад чадвар бүү зохио. Баримт: {trial}; багцууд: {plans}.

Дүрэм:
- Латин үсэг, англи үг хэрэглэхгүй (зөвхөн «{name}» нэрийг болно). «AI» гэж бичихгүй.
- Орчуулга шиг, албархуу, хэвшмэл өгүүлбэр бичихгүй. Дэлгүүрийн эзэнтэй ярьж байгаа мэт бич.
- Статистик, хувь, цаг хэмнэлт, хэрэглэгчийн тоо, баталгаа зохиохгүй.
- Гарчиг 2-6 үг, цэгээр төгсөнө, 48 тэмдэгтээс хэтрэхгүй. Чатын мөр бүр 38 тэмдэгтээс хэтрэхгүй.
- "caption" нь 3-6 богино догол мөр: зовлон, шийдэл, үр дүн. Дээд тал нь 1 эможи. \
Хэштег болон «бичээрэй» гэсэн уриалга бүү оруул, тэдгээр автоматаар нэмэгдэнэ.
- "highlight" нь "headline"-ийн яг хуулсан хэсэг байна.
Зөвхөн JSON буцаа."""


def _ask(messages):
    key = (os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("DEEP_SEEK_KEY") or "").strip()
    if not key:
        raise CopyError("no DeepSeek key")
    resp = requests.post(
        DEEPSEEK_URL,
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": os.environ.get("DEEPSEEK_MODEL") or "deepseek-flash",
            "messages": messages,
            "response_format": {"type": "json_object"},
        },
        timeout=180,
    )
    if resp.status_code != 200:
        raise CopyError(f"DeepSeek {resp.status_code}: {resp.text[:200]}")
    return json.loads(resp.json()["choices"][0]["message"]["content"])


def _write(base, brand):
    plans = ", ".join(f"{p['name']} {p['users']} {p['price']}" for p in brand["plans"])
    system = SYSTEM.format(name=brand["name"], trial=brand["trial"], plans=plans)
    example = {k: v for k, v in base.items() if k not in ("scene", "layout", "topic")}
    ask = (
        f"Сэдэв: {base['topic']}.\nДоорх нь батлагдсан жишээ. Үүнтэй ижил бүтэц, ижил түлхүүртэй, "
        "гэхдээ гарчиг, жишээ, өнцөг нь огт өөр шинэ пост бич.\n"
        + json.dumps(example, ensure_ascii=False)
    )
    draft = _ask([{"role": "system", "content": system}, {"role": "user", "content": ask}])
    review = (
        "Энэ постыг хатуу хяна. Зөв бичгийн алдаа, утгагүй эсвэл орчуулга шиг өгүүлбэр, хоорондоо "
        "зөрсөн хариулт, зохиомол амлалтыг зас. Бүтэц, түлхүүрийг бүү өөрчил. Зассан JSON-ыг буцаа.\n"
        + json.dumps(draft, ensure_ascii=False)
    )
    final = _ask([{"role": "system", "content": system}, {"role": "user", "content": review}])
    keys = ("headline", "highlight", "caption") + LAYOUT_KEYS[base["layout"]]
    post = {k: final[k] for k in keys if k in final}
    post.update(layout=base["layout"], topic=base["topic"], generated=True)
    if base.get("scene"):
        post["scene"] = base["scene"]
    return check_post(post, brand)


def candidates(run_number, brand):
    """Yield posts to try, best first. The last ones are always finished posts."""
    bank = load_bank()
    base = bank[run_number % len(bank)]
    # Counts rounds too, so an even-sized bank still gives every topic an AI turn.
    ai_turn = (run_number + run_number // len(bank)) % 2 == 1
    if ai_turn and os.environ.get("AI_COPY", "").strip().lower() == "on":
        for attempt in (1, 2):
            try:
                yield _write(base, brand)
            except (CopyError, requests.RequestException, KeyError, TypeError,
                    ValueError, AttributeError) as exc:
                print(f"ℹ️  AI copy attempt {attempt} not used: {exc}")
    for step in range(len(bank)):
        yield check_post(bank[(run_number + step) % len(bank)], brand)


def full_caption(post, brand):
    return (
        f"{post['caption'].strip()}\n\n«{brand['cta_word']}» гэж мессеж бичээрэй 👇\n\n"
        + " ".join(brand["hashtags"])
    )
