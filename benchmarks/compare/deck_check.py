"""Check a slide-deck web page the way a person would use it, and save screenshots of every slide.

    uv run --with playwright python benchmarks/compare/deck_check.py PAGE.html [--out DIR] [--slides 7]

Works on any deck, so Codex's output can be checked the same way as L.E.O.C.O.D.E's. Uses the installed Google Chrome.
Prints one JSON line and writes DIR/check.json plus DIR/slide-N.png and DIR/mobile.png. Exit code 0 when every check passes.

Checks: the right number of slides is reachable with the arrow keys, Left goes back, a Next button works, no console or page
errors, no sideways scrolling on a phone, and every slide shows large text that is actually painted (not clipped by a collapsed
container or covered: the browser is asked what it draws at the heading's centre). Detail numbers (SVG shapes, gradients, colours) are reported, not pass/fail:
compare them between arms.
"""
import argparse, hashlib, json, re, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

DETAIL_JS = """() => {
  const shapes = document.querySelectorAll('svg circle, svg ellipse, svg path, svg rect, svg polygon, svg line, svg polyline').length;
  const gradients = document.querySelectorAll('svg linearGradient, svg radialGradient').length;
  const colours = new Set();
  for (const el of document.querySelectorAll('*')) {
    const s = getComputedStyle(el);
    for (const v of [s.color, s.backgroundColor, s.fill, s.stroke]) if (v && v !== 'rgba(0, 0, 0, 0)' && v !== 'none') colours.add(v);
    if (s.backgroundImage.includes('gradient')) colours.add(s.backgroundImage.slice(0, 60));
  }
  return {svg_shapes: shapes, gradients, colours: colours.size, images: document.images.length, text_chars: document.body.innerText.length};
}"""


TEXT_PAINTED_JS = """() => {
  // Some large text (24px or more) is painted: the browser draws that element at its own centre, so a slide whose
  // content is clipped by a collapsed container, covered, or faded out fails. Works whatever tags the deck uses.
  for (const e of document.querySelectorAll('body *')) {
    const s = getComputedStyle(e), r = e.getBoundingClientRect();
    if (parseFloat(s.fontSize) < 24 || !r.width || !r.height || s.visibility === 'hidden' || +s.opacity < 0.05) continue;
    if (![...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim().length > 2)) continue;
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) continue;
    const hit = document.elementFromPoint(x, y);
    if (hit && (hit === e || e.contains(hit))) return true;
  }
  return false;
}"""


def fingerprint(page):
    text = page.evaluate("() => [...document.querySelectorAll('body *')].filter(e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);"
                         " return r.width && r.height && r.right > 0 && r.left < innerWidth && r.bottom > 0 && r.top < innerHeight"
                         " && s.visibility !== 'hidden' && +s.opacity > 0.05 && e.children.length === 0; }).map(e => e.textContent.trim()).join('|')")
    text = re.sub(r"\d", "", text)  # Count-up animations change numbers while the slide stays the same.
    return hashlib.sha1(text.encode()).hexdigest()[:12]


def settle(page, wait=300, tries=12):
    """Fingerprint once the page stops changing, so a slide caught mid-transition is not counted as its own slide."""
    # Wait for CSS transitions and finite animations (fades between slides) to end; looping decorations do not count.
    page.wait_for_function("() => !document.getAnimations().some(a => a.playState === 'running' && a.effect"
                           " && a.effect.getComputedTiming().iterations !== Infinity)", timeout=5000, polling=100)
    last = fingerprint(page)
    for _ in range(tries):
        page.wait_for_timeout(wait)
        now = fingerprint(page)
        if now == last:
            return now
        last = now
    return last


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("page")
    ap.add_argument("--out")
    ap.add_argument("--slides", type=int, default=7)
    args = ap.parse_args()
    page_path = Path(args.page).resolve()
    out = Path(args.out or page_path.parent / "_check").resolve()
    out.mkdir(parents=True, exist_ok=True)
    errors, checks = [], {}
    if not page_path.exists():
        print(json.dumps({"passed": False, "error": f"no page at {page_path}"}))
        sys.exit(1)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("console", lambda m: m.type == "error" and errors.append(m.text))
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(page_path.as_uri())
        page.wait_for_timeout(1200)
        detail = page.evaluate(DETAIL_JS)
        seen = [settle(page)]
        painted = [page.evaluate(TEXT_PAINTED_JS)]
        page.screenshot(path=out / "slide-1.png")
        for i in range(args.slides + 3):
            page.keyboard.press("ArrowRight")
            fp = settle(page)
            if fp == seen[-1]:
                break
            seen.append(fp)
            painted.append(page.evaluate(TEXT_PAINTED_JS))
            page.screenshot(path=out / f"slide-{len(seen)}.png")
        checks["slides_found"] = len(set(seen))
        checks["slide_count_ok"] = len(set(seen)) == args.slides
        checks["text_painted_on_every_slide"] = all(painted)
        detail["slides_with_text_painted"] = f"{sum(painted)} of {len(painted)}"
        detail["text_painted_per_slide"] = painted
        before = settle(page)
        page.keyboard.press("ArrowLeft")
        checks["left_goes_back"] = settle(page) != before
        page.goto(page_path.as_uri())
        page.wait_for_timeout(1000)
        start = settle(page)
        nxt = page.get_by_role("button", name="next").or_(page.get_by_role("link", name="next"))
        try:
            nxt.first.click(timeout=2000)
            checks["next_button_works"] = settle(page) != start
        except Exception:
            checks["next_button_works"] = False
        mobile = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        mobile.on("pageerror", lambda e: errors.append(str(e)))
        mobile.goto(page_path.as_uri())
        mobile.wait_for_timeout(1000)
        checks["mobile_no_sideways_scroll"] = mobile.evaluate("() => document.documentElement.scrollWidth <= innerWidth + 1")
        mobile.screenshot(path=out / "mobile.png")
        browser.close()
    checks["no_console_errors"] = not errors
    passed = all(v for k, v in checks.items() if isinstance(v, bool))
    result = {"page": str(page_path), "passed": passed, "checks": checks, "detail": detail, "bytes": page_path.stat().st_size,
              "errors": errors[:10], "screenshots": str(out)}
    (out / "check.json").write_text(json.dumps(result, indent=1))
    print(json.dumps(result))
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
