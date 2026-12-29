"""Automated Apple Design Skill (HIG & WCAG >= 4.5:1) compliance tests."""

from __future__ import annotations

import pathlib
import re
import unittest

TOOLS_DIR = pathlib.Path(__file__).resolve().parent.parent
WEB_DIR = TOOLS_DIR / "web"
CSS_FILE = WEB_DIR / "styles" / "apple-notes.css"
HTML_FILE = WEB_DIR / "index.html"
APP_JS = WEB_DIR / "js" / "app.js"


def parse_color(value: str) -> tuple[float, float, float, float]:
    s = value.strip().lower()
    m = re.match(r"^#([0-9a-f]{6})$", s)
    if m:
        v = int(m.group(1), 16)
        return float((v >> 16) & 255), float((v >> 8) & 255), float(v & 255), 1.0
    m = re.match(r"^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)$", s)
    if m:
        return float(m.group(1)), float(m.group(2)), float(m.group(3)), 1.0 if m.group(4) is None else float(m.group(4))
    raise ValueError(f"Unrecognized color: {value}")


def composite(fg: tuple[float, float, float, float], bg: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    a = fg[3]
    return (
        a * fg[0] + (1.0 - a) * bg[0],
        a * fg[1] + (1.0 - a) * bg[1],
        a * fg[2] + (1.0 - a) * bg[2],
        1.0,
    )


def luminance(rgb: tuple[float, float, float, float]) -> float:
    def ch(v: float) -> float:
        c = v / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * ch(rgb[0]) + 0.7152 * ch(rgb[1]) + 0.0722 * ch(rgb[2])


def contrast_ratio(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = (la, lb) if la >= lb else (lb, la)
    return (hi + 0.05) / (lo + 0.05)


def extract_theme_vars(css: str) -> tuple[dict[str, str], dict[str, str]]:
    text = re.sub(r"/\*[\s\S]*?\*/", "", css)
    stack: list[tuple[str, list[str]]] = []
    blocks: list[tuple[list[str], str, dict[str, str]]] = []
    buf = ""
    for ch in text:
        if ch == "{":
            stack.append((re.sub(r"\s+", " ", buf.strip()), []))
            buf = ""
        elif ch == ";":
            if stack:
                stack[-1][1].append(buf)
            buf = ""
        elif ch == "}":
            if stack:
                sel, decls = stack.pop()
                if buf.strip():
                    decls.append(buf)
                parsed: dict[str, str] = {}
                for d in decls:
                    if ":" in d:
                        k, v = d.split(":", 1)
                        parsed[k.strip()] = v.strip()
                blocks.append(([f[0] for f in stack], sel, parsed))
            buf = ""
        else:
            buf += ch

    light: dict[str, str] = {}
    dark: dict[str, str] = {}
    for ctx, sel, decls in blocks:
        if not ctx and sel == ":root":
            light.update(decls)
        if ctx == ["@media (prefers-color-scheme: dark)"] and ':root:not([data-theme="light"])' in sel:
            dark.update(decls)
        if not ctx and sel == ':root[data-theme="dark"]':
            dark.update(decls)
    return light, {**light, **dark}


class TestAppleDesignAudit(unittest.TestCase):
    def test_wcag_contrast_all_pairs_light_and_dark(self) -> None:
        css = CSS_FILE.read_text(encoding="utf-8")
        light, dark = extract_theme_vars(css)
        white = (255.0, 255.0, 255.0, 1.0)

        for mode_name, v in (("light", light), ("dark", dark)):
            bg_grouped = parse_color(v["--bg-grouped"])
            bg_cell = parse_color(v["--bg-cell"])
            fill2 = parse_color(v["--fill-2"])
            fill_on_cell = composite(fill2, bg_cell)
            fill_on_grouped = composite(fill2, bg_grouped)
            sel_on_cell = composite(parse_color(v["--surface-selected"]), bg_cell)
            glass_on_grouped = composite(parse_color(v["--glass-bg"]), bg_grouped)
            fill_on_glass = composite(fill2, glass_on_grouped)
            sel_on_glass = composite(parse_color(v["--surface-selected"]), glass_on_grouped)

            pairs = [
                ("label / bg-grouped", composite(parse_color(v["--label"]), bg_grouped), bg_grouped),
                ("label-2 / bg-cell", composite(parse_color(v["--label-2"]), bg_cell), bg_cell),
                ("label-2 / bg-grouped", composite(parse_color(v["--label-2"]), bg_grouped), bg_grouped),
                ("label-2 / glass sidebar footer", composite(parse_color(v["--label-2"]), glass_on_grouped), glass_on_grouped),
                ("placeholder / field", composite(parse_color(v["--placeholder"]), fill_on_grouped), fill_on_grouped),
                ("white / accent-fill", white, composite(parse_color(v["--accent-fill"]), white)),
                ("accent-text / fill-2 on cell", composite(parse_color(v["--accent-text"]), fill_on_cell), fill_on_cell),
                ("accent-text / sync pill on glass", composite(parse_color(v["--accent-text"]), fill_on_glass), fill_on_glass),
                ("accent-text / sync pill hover", composite(parse_color(v["--accent-text"]), sel_on_glass), sel_on_glass),
                ("accent-text / bg-cell", composite(parse_color(v["--accent-text"]), bg_cell), bg_cell),
                ("white / red-fill", white, composite(parse_color(v["--red-fill"]), white)),
                ("green-text / fill-2 on cell", composite(parse_color(v["--green-text"]), fill_on_cell), fill_on_cell),
                ("orange-text / fill-2 on cell", composite(parse_color(v["--orange-text"]), fill_on_cell), fill_on_cell),
                ("red-text / fill-2 on cell", composite(parse_color(v["--red-text"]), fill_on_cell), fill_on_cell),
                ("red-text / glass sidebar footer", composite(parse_color(v["--red-text"]), glass_on_grouped), glass_on_grouped),
                ("accent-text / selected", composite(parse_color(v["--accent-text"]), sel_on_cell), sel_on_cell),
            ]
            for name, fg, bg in pairs:
                ratio = contrast_ratio(fg, bg)
                self.assertGreaterEqual(
                    ratio,
                    4.5,
                    f"{mode_name} contrast fail for {name}: {ratio:.2f}:1 < 4.5:1",
                )

    def test_accessibility_media_queries_and_layer_discipline(self) -> None:
        css = CSS_FILE.read_text(encoding="utf-8")
        html = HTML_FILE.read_text(encoding="utf-8")
        js = APP_JS.read_text(encoding="utf-8")

        # Required system preference media queries
        self.assertIn("@media (prefers-color-scheme: dark)", css)
        self.assertIn("@media (prefers-reduced-motion: reduce)", css)
        self.assertIn("@media (prefers-reduced-transparency: reduce)", css)
        self.assertIn("@media (prefers-contrast: more)", css)

        # No external CDN fonts, scripts, or stylesheets (web-build.md)
        self.assertNotRegex(html + css, r"https?://(?:fonts\.googleapis|cdn\.|unpkg\.com|cdnjs\.)")

        # No app-specific light/dark appearance toggle in UI (dark-mode.md)
        self.assertNotIn("toggleTheme", js)
        self.assertNotIn("data-theme", html)
        self.assertNotIn("dataset.theme", js)

        # Liquid Glass ONLY on functional chrome (sidebar, toolbar, tabbar), never content cards/sheets
        glass_elements = re.findall(r'<(\w+)[^>]*class="[^"]*\bglass\b[^"]*"', html)
        self.assertTrue(glass_elements, "Expected Liquid Glass on functional navigation chrome")
        for tag in glass_elements:
            self.assertIn(tag, ("aside", "header", "nav"), f"Liquid Glass misplaced on <{tag}> content element")

        # Anti-data-loss guard, command palette, multi-select, and literal source editor protections
        self.assertNotIn("user-scalable=no", html)
        self.assertIn("beforeunload", js)
        self.assertIn("localStorage", js)
        self.assertIn("sheet-unsaved", html)
        self.assertIn("sheet-palette", html)
        self.assertIn("sheet-rename", html)
        self.assertIn("sheet-batch-move", html)
        self.assertIn("batch-action-bar", html)
        self.assertIn("attachLiteralSourceGuard", js)
        self.assertIn("beforeinput", js)

        # Every source textarea must disable OS autocorrect / autocapitalize / spellcheck
        textareas = re.findall(r"<textarea\b[^>]*>", html + "\n" + js)
        self.assertGreaterEqual(len(textareas), 3, "Expected >= 3 source textareas (editor, new note, conflict merge)")
        for ta in textareas:
            self.assertIn('autocorrect="off"', ta, f"Missing autocorrect=off on {ta}")
            self.assertIn('autocapitalize="off"', ta, f"Missing autocapitalize=off on {ta}")
            self.assertIn('autocomplete="off"', ta, f"Missing autocomplete=off on {ta}")
            self.assertIn('spellcheck="false"', ta, f"Missing spellcheck=false on {ta}")

        # Graph proportion contract & uniform toolbar height + progressive side-panel toggles
        self.assertIn("max-width: 860px", css)
        self.assertIn("aspect-ratio: 760 / 420", css)
        self.assertIn("height: calc(60px + env(safe-area-inset-top))", css)
        self.assertIn('data-list-hidden="false"', html)


if __name__ == "__main__":
    unittest.main()
