"""Results chart for the README: one panel per task, one bar per agent (tokens), each bar labeled with outcome and time.

    python benchmarks/compare/make_chart.py cmp1/summary.json OUT.png
Renders HTML/SVG and screenshots it with Playwright (uv run --with playwright).
"""
import json, subprocess, sys, tempfile
from pathlib import Path

AGENTS = [("tree", "leocode · tree", "#257de0"), ("flat", "leocode · flat", "#f47230"),
          ("codex", "Codex CLI", "#00b894"), ("hermes", "Hermes Agent", "#6a4ce2")]
TASKS = [("fix", "fix — repair a library so its tests pass"), ("build", "build — todo app from an empty folder"),
         ("long", "long — add auth to an API, document it"), ("deck", "deck — 7-slide website, checked in a browser")]
W, BAR, GAP, LABEL_W, PANEL_W = 1100, 22, 2, 150, 640


def k(n):
    return f"{n / 1000:,.0f}k" if n and n >= 1000 else str(n or 0)


def panel(rows, task, title, top, scale):
    svg = [f'<text x="0" y="{top}" class="h">{title}</text>']
    y = top + 14
    for key, name, color in AGENTS:
        r = next((x for x in rows if x["task"] == task and x["agent"] == key), None)
        svg.append(f'<text x="0" y="{y + 16}" class="n">{name}</text>')
        if r is None:
            svg.append(f'<text x="{LABEL_W}" y="{y + 16}" class="m">no result yet</text>')
        else:
            tokens = r["tokens"] or 0
            w = max(4, tokens * scale) if tokens else 0
            if w:
                fill = color if r["passed"] else "url(#hatch-" + key + ")"
                svg.append(f'<rect x="{LABEL_W}" y="{y}" width="{w:.1f}" height="{BAR}" rx="4" fill="{fill}" '
                           f'stroke="{color}" stroke-width="{0 if r["passed"] else 1.5}"/>')
            outcome = "✓ passed" if r["passed"] else "✗ failed"
            detail = f'{outcome} · {r["seconds"]} s · ' + (f'{k(tokens)} tokens' if r['tokens'] is not None else 'tokens not reported')
            if r.get("cached"):
                detail += f' ({k(r["cached"])} cached)'
            if not r["passed"] and r.get("note"):
                detail += f' — {r["note"]}'
            svg.append(f'<text x="{LABEL_W + w + 8}" y="{y + 16}" class="{"v" if r["passed"] else "f"}">{detail}</text>')
        y += BAR + 8 + GAP
    return svg, y + 26


def main(summary, out):
    rows = json.loads(Path(summary).read_text())
    biggest = max((r["tokens"] or 0) for r in rows) or 1
    scale = (PANEL_W - LABEL_W - 260) / biggest
    defs = "".join(f'<pattern id="hatch-{key}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
                   f'<rect width="6" height="6" fill="#fff"/><rect width="2" height="6" fill="{c}"/></pattern>' for key, _, c in AGENTS)
    body, y = [], 96
    for task, title in TASKS:
        part, y = panel(rows, task, title, y, scale)
        body += part
    height = y + 30
    models = "leocode and Codex: gpt-5.6-sol (ChatGPT sign-in). Hermes: stepfun/step-3.7-flash:free (Nous Portal, free)."
    html = f"""<!doctype html><meta charset="utf-8"><style>
body{{margin:0;background:#fff;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,sans-serif}}
.t{{font-size:20px;font-weight:650;fill:#191919}} .s{{font-size:13px;fill:#666}} .h{{font-size:15px;font-weight:600;fill:#191919}}
.n{{font-size:13px;fill:#191919}} .v{{font-size:12.5px;fill:#191919}} .f{{font-size:12.5px;fill:#666}} .m{{font-size:12.5px;fill:#999}}
</style><svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{height}" viewBox="-24 0 {W} {height}"><defs>{defs}</defs>
<text x="0" y="28" class="t">Same tasks, same hidden tests: leocode against Codex CLI and Hermes Agent</text>
<text x="0" y="50" class="s">Bar length: total tokens (input + output). Hatched bar: the run failed its hidden tests. One run each, 3 December 2026.</text>
{''.join(body)}
<text x="0" y="{height - 14}" class="s">{models}</text></svg>"""
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "chart.html"
        page.write_text(html)
        shot = ("from playwright.sync_api import sync_playwright\nimport sys\nwith sync_playwright() as p:\n"
                " b=p.chromium.launch(channel=\"chrome\"); pg=b.new_page(viewport={'width':%d,'height':%d}, device_scale_factor=2)\n"
                " pg.goto('file://'+sys.argv[1]); pg.screenshot(path=sys.argv[2], full_page=True); b.close()\n") % (W, height)
        subprocess.run(["uv", "run", "-q", "--with", "playwright", "python", "-c", shot, str(page), str(Path(out).resolve())], check=True)
    Path(out).with_suffix(".html").write_text(html)


if __name__ == "__main__":
    main(*sys.argv[1:3])
