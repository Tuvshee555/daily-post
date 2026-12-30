"""Renders finished 4:5 posters (1440x1800 JPEG) from Mongolian copy.

The text is real HTML text set in Montserrat, so every letter is always
correct. Headlines shrink until they fit; copy that still doesn't fit raises
PosterError instead of producing a broken poster.
"""

import base64
import html
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WIDTH, HEIGHT = 1080, 1350
SCALE = 1440 / WIDTH  # Instagram's maximum width

ICONS = {
    "logo": '<svg viewBox="0 0 52 52"><path fill="{c}" d="M14 4h24a12 12 0 0 1 12 12v14a12 12 0 0 1-12 12H26L13 51v-9.1A12 12 0 0 1 2 30V16A12 12 0 0 1 14 4z"/><circle cx="18" cy="23" r="4" fill="{d}"/><circle cx="34" cy="23" r="4" fill="{d}"/></svg>',
    "send": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"><path d="M21 11.5a8.4 8.4 0 0 1-12.3 7.4L3 21l2.1-5.7A8.4 8.4 0 1 1 21 11.5z"/></svg>',
    "yes": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.4" stroke-linejoin="round" stroke-linecap="round"><path d="M4 12.5l5.5 5.5L20 7"/></svg>',
    "no": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.4" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
}

# Shrinks the headline until the whole poster fits, then reports overflow.
FIT_JS = """() => {
  const h = document.querySelector('h1'), body = document.querySelector('.body');
  const maxH = body.dataset.head * 1;
  let size = 112;
  const kids = [...body.children], pad = parseFloat(getComputedStyle(body).paddingBottom);
  const spill = () => kids.length > 0 && Math.max(...kids.map(e => e.getBoundingClientRect().bottom))
    > body.getBoundingClientRect().bottom - pad + 1;
  const bad = () => spill() || h.scrollWidth > h.clientWidth + 1 || h.offsetHeight > maxH ||
    body.scrollHeight > body.clientHeight + 1;
  while (size > 62 && bad()) { size -= 2; h.style.fontSize = size + 'px';
    h.style.letterSpacing = (-size * 0.031) + 'px'; }
  const problems = bad() ? ['headline/body'] : [];
  const p = document.querySelector('.poster').getBoundingClientRect();
  for (const el of document.querySelectorAll('.poster *:not(.bg):not(svg):not(svg *)')) {
    const r = el.getBoundingClientRect();
    if (r.right > p.right - 40 || r.bottom > p.bottom - 40 || r.left < 40 ||
        el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).display !== 'inline')
      problems.push(el.className || el.tagName);
  }
  const msgs = [...body.children].map(e => e.getBoundingClientRect());
  if (!body.closest('.compare')) for (let i = 1; i < msgs.length; i++)
    if (msgs[i].top < msgs[i-1].bottom + (body.closest('.price') ? -1 : 8)) problems.push('crowded');
  return {size, problems, fonts: document.fonts.check('800 40px Mont')};
}"""


class PosterError(RuntimeError):
    pass


def _e(text):
    # Glue particles to the word before them and units to their number, so a
    # line never starts with "нь" or "ч" or ends with a bare number.
    text = re.sub(r" (?=(?:ч|нь|уу|үү|юу|вэ|бэ|юм)(?:[\s.,!?»]|$))", "\u00a0", str(text))
    text = re.sub(r"(?<=\d) (?=[а-яөүё])", "\u00a0", text)
    return html.escape(text, quote=True)


def _headline(post):
    head, mark = _e(post["headline"]), _e(post.get("highlight") or "")
    return head.replace(mark, f"<em>{mark}</em>", 1) if mark else head


def _body(post, brand):
    kind = post["layout"]
    if kind == "chat":
        c = {k: _e(v) for k, v in post["chat"].items()}
        return (
            f'<div class="chathead"><span>{_e(post["shop"])} · жишээ</span>'
            f'<span class="t">{c["time"]}</span></div>'
            f'<div class="msg q">{c["q1"]}</div><div class="msg a">{c["a1"]}</div>'
            f'<div class="prod"><div><b>{c["product"]}</b><span>{c["detail"]}</span></div>'
            f'<strong>{c["price"]}</strong></div>'
            f'<div class="msg q">{c["q2"]}</div><div class="msg a">{c["a2"]}</div>'
        )
    if kind == "missed":
        last = len(post["messages"]) - 1
        return "".join(
            f'<div class="note{" last" if i == last else ""}"><time>{_e(m["time"])}</time>'
            f'<span>{_e(m["text"])}</span></div>'
            for i, m in enumerate(post["messages"])
        )
    if kind == "compare":
        def col(side, icon):
            rows = "".join(f"<p>{ICONS[icon]}<span>{_e(t)}</span></p>" for t in post[side])
            return f'<div class="col {side[0]}"><h2>{_e(post[side + "_title"])}</h2>{rows}</div>'
        return col("left", "no") + col("right", "yes")
    if kind == "price":
        return "".join(
            f'<div class="plan{" pop" if p.get("popular") else ""}"><b>{_e(p["name"])}</b>'
            f'<span>{_e(p["users"])}</span><strong>{_e(p["price"])}</strong></div>'
            for p in brand["plans"]
        )
    return ""  # photo


def build_html(post, brand, photo=None):
    kind = "photo" if photo else post["layout"]
    dark = kind in ("missed", "price", "photo")
    logo = ICONS["logo"].format(c="#fff" if dark else "#2563eb",
                                d="#2563eb" if dark else "#fff")
    font = base64.b64encode((ROOT / "fonts/Montserrat.ttf").read_bytes()).decode()
    bg = ""
    if photo:
        mime = "image/jpeg" if photo[:2] == b"\xff\xd8" else "image/png"
        uri = f"data:{mime};base64,{base64.b64encode(photo).decode()}"
        bg = f'<div class="bg" style="background-image:url({uri})"></div>'
    sub = f'<p class="sub">{_e(post["sub"])}</p>' if post.get("sub") else ""
    max_head = {"compare": 360, "missed": 380}.get(kind, 370)
    return f"""<!doctype html><html lang="mn"><meta charset="utf-8"><style>
@font-face{{font-family:Mont;font-weight:100 900;src:url(data:font/ttf;base64,{font})}}
{(ROOT / "poster.css").read_text(encoding="utf-8")}</style>
<div class="poster {kind}">{bg}
<div class="top"><div class="brand">{logo}{_e(brand["name"])}</div>
<div class="tag">{_e(brand["tagline"])}</div></div>
<h1>{_headline(post)}</h1>{sub}
<div class="body" data-head="{max_head}">{"" if photo else _body(post, brand)}</div>
<div class="foot"><div class="cta">{ICONS["send"]}«{_e(brand["cta_word"])}» гэж бичээрэй</div>
<div class="trial">{_e(brand["trial"])}</div></div>
</div></html>"""


def render(post, brand, photo=None):
    """Return JPEG bytes. Raises PosterError if the copy can't fit cleanly."""
    from playwright.sync_api import sync_playwright

    exe = os.environ.get("CHROME_PATH")
    launch = {"executable_path": exe} if exe else {"channel": "chrome"}
    with sync_playwright() as p:
        browser = p.chromium.launch(**launch)
        try:
            page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT},
                                    device_scale_factor=SCALE)
            page.set_content(build_html(post, brand, photo))
            page.evaluate("document.fonts.load('800 40px Mont').then(() => document.fonts.ready)"
                          ".then(() => true)")
            fit = page.evaluate(FIT_JS)
            if not fit["fonts"]:
                raise PosterError("Montserrat did not load")
            if fit["problems"]:
                raise PosterError(f"copy does not fit: {sorted(set(fit['problems']))}")
            return page.screenshot(type="jpeg", quality=94)
        finally:
            browser.close()
