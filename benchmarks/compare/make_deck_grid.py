"""Side-by-side first slides of the deck task, from each run's own deck_check screenshots.

    python benchmarks/compare/make_deck_grid.py cmp1 OUT.png
"""
import base64, json, subprocess, sys, tempfile
from pathlib import Path

AGENTS = [("tree", "leocode · tree"), ("flat", "leocode · flat"), ("codex", "Codex CLI"), ("hermes", "Hermes Agent")]


def main(folder, out):
    folder = Path(folder)
    cells = []
    for key, name in AGENTS:
        result = folder / f"deck-{key}.json"
        shot = folder / f"deck-{key}" / "_check" / "slide-1.png"
        if not result.exists():
            continue
        r = json.loads(result.read_text())
        passed = (r.get("graded") or {}).get("passed")
        caption = f"{name} — {'passed' if passed else 'failed'} the checks · {r.get('seconds')} s"
        img = (f'<img src="data:image/png;base64,{base64.b64encode(shot.read_bytes()).decode()}">' if shot.exists()
               else '<div class="none">no page was made</div>')
        cells.append(f'<figure>{img}<figcaption>{caption}</figcaption></figure>')
    html = f"""<!doctype html><meta charset="utf-8"><style>
body{{margin:0;padding:24px;background:#fff;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,sans-serif;width:1392px}}
h1{{font-size:20px;margin:0 0 4px;color:#191919}} p{{margin:0 0 18px;color:#666;font-size:13px}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:18px}} figure{{margin:0}}
img,.none{{width:100%;aspect-ratio:1440/900;border:1px solid #ddd;border-radius:6px;display:block;object-fit:cover}}
.none{{display:flex;align-items:center;justify-content:center;color:#999;background:#f6f6f6}}
figcaption{{font-size:13px;color:#191919;margin-top:6px}}
</style><h1>"All About Cookies": the same prompt, first slide from each agent</h1>
<p>Captured by the deck checker at 1440 × 900. One run each, 3 December 2026.</p><div class="grid">{''.join(cells)}</div>"""
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "grid.html"
        page.write_text(html)
        shot = ("from playwright.sync_api import sync_playwright\nimport sys\nwith sync_playwright() as p:\n"
                " b=p.chromium.launch(channel='chrome'); pg=b.new_page(viewport={'width':1440,'height':900})\n"
                " pg.goto('file://'+sys.argv[1]); pg.screenshot(path=sys.argv[2], full_page=True, type='jpeg', quality=82); b.close()\n")
        subprocess.run(["uv", "run", "-q", "--with", "playwright", "python", "-c", shot, str(page), str(Path(out).resolve())], check=True)


if __name__ == "__main__":
    main(*sys.argv[1:3])
