"""Design review 2026-12-10, Part 3: one palette for the web app and the terminal, generated from design/tokens.json."""
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOKENS = json.loads((ROOT / "design" / "tokens.json").read_text())


def luminance(hex_colour):
    channels = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_generated_files_are_up_to_date():
    result = subprocess.run([sys.executable, str(ROOT / "design" / "build_tokens.py"), "--check"], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout


def test_text_colours_pass_wcag_aa_and_controls_pass_3_to_1():
    """W1 and W2: measured on the page and sidebar backgrounds of both themes."""
    backgrounds = {"dark": ["#151515", "#121212", "#1a1a1a"], "light": ["#ffffff", "#fafafa"]}
    for theme, surfaces in backgrounds.items():
        for surface in surfaces:
            for name in ("ok", "warn", "error", "muted", "subtle"):
                assert contrast(TOKENS["color"][name][theme], surface) >= 4.5, (theme, name, surface)
            assert contrast(TOKENS["color"]["border-strong"][theme], surface) >= 3, (theme, surface)


def test_the_web_and_the_terminal_use_the_same_status_colours():
    sys.path.insert(0, str(ROOT / "leo-cli"))
    from leo_cli import theme
    for name in ("dark", "light"):
        spec = theme.THEMES[name]
        assert spec["ok"] == TOKENS["color"]["ok"][name] and spec["warn"] == TOKENS["color"]["warn"][name]
        assert spec["error"] == TOKENS["color"]["error"][name] and spec["accent"] == TOKENS["color"]["info"][name]


def test_the_stylesheet_has_no_status_hex_outside_the_tokens():
    css = (ROOT / "frontend" / "src" / "styles" / "global.css").read_text()
    assert css.startswith("@import './tokens.css';")
    old = ["#c56868", "#d06a6a", "#6fb37d", "#78b998", "#8ec7a8", "#d0a35a", "#ca986b", "#929292"]
    assert not [hex_colour for hex_colour in old if hex_colour in css]
    sizes = {float(size) for size in re.findall(r"font-size: ([0-9.]+)px", css)}
    assert sizes <= {16.0}, sizes  # Only the 16 px phone textarea (no iOS zoom); everything else uses the type scale.
    assert "font-size: 9px" not in css and "font-size: 10px" not in css
    assert not re.findall(r"font-size: [0-9.]+rem", css)  # rem sizes bypass the scale too.
