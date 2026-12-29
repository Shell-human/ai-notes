"""Automated Apple Design Skill (HIG & WCAG >= 4.5:1) compliance tests."""

from __future__ import annotations

import pathlib
import re
import shutil
import subprocess
import unittest

TOOLS_DIR = pathlib.Path(__file__).resolve().parent.parent
WEB_DIR = TOOLS_DIR / "web"
CSS_FILE = WEB_DIR / "styles" / "apple-notes.css"
HTML_FILE = WEB_DIR / "index.html"
APP_JS = WEB_DIR / "js" / "app.js"
MD_JS = WEB_DIR / "js" / "markdown.js"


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
            bg_main = parse_color(v["--bg"])
            surface_code = parse_color(v["--surface-code"])
            mark_on_bg = composite(parse_color(v["--mark-bg"]), bg_main)
            fill2 = parse_color(v["--fill-2"])
            fill_on_cell = composite(fill2, bg_cell)
            fill_on_grouped = composite(fill2, bg_grouped)
            sel_on_cell = composite(parse_color(v["--surface-selected"]), bg_cell)
            glass_on_grouped = composite(parse_color(v["--glass-bg"]), bg_grouped)
            fill_on_glass = composite(fill2, glass_on_grouped)
            sel_on_glass = composite(parse_color(v["--surface-selected"]), glass_on_grouped)

            pairs = [
                ("label / bg-grouped", composite(parse_color(v["--label"]), bg_grouped), bg_grouped),
                ("label / mark highlight", composite(parse_color(v["--label"]), mark_on_bg), mark_on_bg),
                ("label-2 / bg-cell", composite(parse_color(v["--label-2"]), bg_cell), bg_cell),
                ("label-2 / bg-grouped", composite(parse_color(v["--label-2"]), bg_grouped), bg_grouped),
                ("label-2 / surface-code (blockquote)", composite(parse_color(v["--label-2"]), surface_code), surface_code),
                ("label-2 / glass sidebar footer", composite(parse_color(v["--label-2"]), glass_on_grouped), glass_on_grouped),
                ("placeholder / field", composite(parse_color(v["--placeholder"]), fill_on_grouped), fill_on_grouped),
                ("white / accent-fill", white, composite(parse_color(v["--accent-fill"]), white)),
                ("accent-text / fill-2 on cell", composite(parse_color(v["--accent-text"]), fill_on_cell), fill_on_cell),
                ("accent-text / sync pill on glass", composite(parse_color(v["--accent-text"]), fill_on_glass), fill_on_glass),
                ("accent-text / sync pill hover", composite(parse_color(v["--accent-text"]), sel_on_glass), sel_on_glass),
                ("accent-text / bg-cell (blockquote wikilink)", composite(parse_color(v["--accent-text"]), bg_cell), bg_cell),
                ("accent-text / surface-code (callout info)", composite(parse_color(v["--accent-text"]), surface_code), surface_code),
                ("green-text / surface-code (callout tip)", composite(parse_color(v["--green-text"]), surface_code), surface_code),
                ("orange-text / surface-code (callout warn)", composite(parse_color(v["--orange-text"]), surface_code), surface_code),
                ("red-text / surface-code (callout danger)", composite(parse_color(v["--red-text"]), surface_code), surface_code),
                ("red-text / bg-cell (selected row conflict pill)", composite(parse_color(v["--red-text"]), bg_cell), bg_cell),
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

        # Graph proportion contract, elastic 60px toolbar height, modal focus trap & mobile browse parity
        self.assertIn("max-width: 860px", css)
        self.assertIn("aspect-ratio: 760 / 420", css)
        self.assertIn("min-height: calc(3.75rem + env(safe-area-inset-top))", css)
        self.assertIn('data-list-hidden="false"', html)
        self.assertIn('id="sheet-browse"', html)
        self.assertIn('id="btn-mobile-browse"', html)
        self.assertIn("appRoot.inert = true", js)
        self.assertIn("aria-multiselectable", js)

    def test_markdown_renderer_edge_cases(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        script = r"""
import assert from 'node:assert/strict';
import { renderMarkdown, slugifyHeading } from './markdown.js';

const lookup = new Map([['Target Note', '10-notes/Target-Note.md']]);

// 1. Inline styles, nested emphasis, underscore word-safety, multi-backtick code, highlight
const inlineHtml = renderMarkdown(
  'Text **bold**, *it*, _under_, snake_case_var, ***bi***, **nested *it* bold**, **nested *italic inside bold***, ==hi==, ~~del~~, ``a `tick` b``.',
  lookup
);
assert.match(inlineHtml, /<strong>bold<\/strong>/);
assert.match(inlineHtml, /<em>it<\/em>/);
assert.match(inlineHtml, /<em>under<\/em>/);
assert.ok(inlineHtml.includes('snake_case_var'), 'snake_case must not be italicized');
assert.match(inlineHtml, /<strong><em>bi<\/em><\/strong>/);
assert.match(inlineHtml, /<strong>nested <em>it<\/em> bold<\/strong>/);
assert.match(inlineHtml, /<strong>nested <em>italic inside bold<\/em><\/strong>/);
assert.match(inlineHtml, /<mark>hi<\/mark>/);
assert.match(inlineHtml, /<del>del<\/del>/);
assert.ok(inlineHtml.includes('<code>a `tick` b</code>'));

// 2. Links, balanced parens, same-page anchor, wikilink heading, escaped wikilink, images, XSS & HTML comments
const linksHtml = renderMarkdown([
  '<!-- hidden comment -->',
  '[Wiki](https://en.wikipedia.org/wiki/Foo_(bar))',
  '[Evil](javascript:alert(1))',
  '[Jump](#deep-section)',
  '[[Target Note#Deep Section]] and \\[[Not A Link]]',
  '![Alt text](/attachments/sample.png)',
  '![[sample.png|240]]',
  '<script>window.__xss=1</script> <img src=x onerror=alert(1)>',
].join('\n\n'), lookup);
assert.ok(!linksHtml.includes('hidden comment'));
assert.ok(linksHtml.includes('href="https://en.wikipedia.org/wiki/Foo_(bar)"'));
assert.ok(!linksHtml.includes('javascript:'), 'javascript URL must be blocked');
assert.ok(!linksHtml.includes('</a>)'), 'balanced parens must not leak trailing )');
assert.ok(linksHtml.includes('href="#deep-section" class="md-anchor-link"') && !linksHtml.includes('href="#deep-section" target="_blank"'));
assert.ok(linksHtml.includes('data-target-heading="Deep Section"'));
assert.ok(linksHtml.includes('[[Not A Link]]') && !linksHtml.includes('data-wikilink="Not A Link"'));
assert.ok(linksHtml.includes('<figure class="note-figure"><img src="/attachments/sample.png" alt="Alt text"'));
assert.ok(linksHtml.includes('max-width:min(100%, 240px)'));
assert.ok(!linksHtml.includes('<script>') && !linksHtml.includes('<img src=x') && linksHtml.includes('&lt;script&gt;'));

// 3. Recursive nested lists & task lists
const listHtml = renderMarkdown([
  '- L1',
  '  - L2',
  '    - L3',
  '  1. Mixed OL',
  '',
  '- [x] Done',
  '- [ ] Todo',
].join('\n'), lookup);
assert.ok(listHtml.includes('<ul><li>L1\n<ul><li>L2\n<ul><li>L3</li></ul></li></ul>\n<ol><li>Mixed OL</li></ol></li>'));
assert.ok(listHtml.includes('class="task-list"') && listHtml.includes('task-box--checked'));

// 4. Recursive blockquotes & Obsidian Callouts
const quoteHtml = renderMarkdown([
  '> Para 1',
  '>',
  '> Para 2',
  '> > Nested quote',
  '> - Inner bullet',
  '',
  '> [!WARNING] Watch Out',
  '> Careful **here**.',
].join('\n'), lookup);
assert.ok(quoteHtml.includes('<blockquote><p>Para 1</p>\n<p>Para 2</p>\n<blockquote><p>Nested quote</p></blockquote>\n<ul><li>Inner bullet</li></ul></blockquote>'));
assert.ok(quoteHtml.includes('<aside class="callout callout--warn">') && quoteHtml.includes('Watch Out'));

// 5. GFM Table: scroll wrapper, alignment, pipe inside code & escaped pipe
const tableHtml = renderMarkdown([
  '| Name | Center | Right | Code | Status |',
  '| :--- | :---: | ---: | :--- | :--- |',
  '| Merge | Yes | 100% | `a | b` | OK |',
  '| Esc | Mid | 2 | foo \\| bar | Pass |',
].join('\n'), lookup);
assert.ok(tableHtml.includes('<div class="table-wrap"'));
assert.ok(tableHtml.includes('style="text-align:center"') && tableHtml.includes('style="text-align:right"'));
assert.equal((tableHtml.match(/<th\b/g) || []).length, 5);
assert.equal((tableHtml.match(/<td\b/g) || []).length, 10, 'Each of 2 rows must have exactly 5 td cells');

// 6. Headings slug IDs (including CJK), 4-backtick nested fence, paragraph followed directly by HR
const miscHtml = renderMarkdown([
  '## Deep Section',
  '## 中文 标题',
  '````markdown',
  '```js',
  'const x = 1;',
  '```',
  '````',
  'Paragraph right before rule',
  '---',
  'After rule',
].join('\n'), lookup);
assert.ok(miscHtml.includes('<h2 id="deep-section">Deep Section</h2>'));
assert.equal(slugifyHeading('中文 标题'), '中文-标题');
assert.ok(miscHtml.includes('<h2 id="中文-标题">中文 标题</h2>'));
assert.ok(miscHtml.includes('code-copy-btn') && miscHtml.includes('const x = 1;'));
assert.ok(miscHtml.includes('<p>Paragraph right before rule</p>\n<hr>\n<p>After rule</p>'));
console.log('markdown.js tests OK');
"""
        proc = subprocess.run(
            [node, "--input-type=module", "-e", script],
            cwd=MD_JS.parent,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
