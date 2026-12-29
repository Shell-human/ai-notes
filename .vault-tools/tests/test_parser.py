"""Unit tests for frontmatter, wikilink, excerpt, and date parsing."""

from __future__ import annotations

import pathlib
import sys
import unittest

TOOLS_DIR = pathlib.Path(__file__).resolve().parent.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from ai_notes.parser import (
    count_words,
    extract_excerpt,
    extract_headings,
    extract_wikilinks,
    format_frontmatter,
    is_valid_iso_date,
    parse_frontmatter,
    parse_note_text,
)


class TestParser(unittest.TestCase):
    def test_frontmatter_inline_and_block_yaml_and_crlf(self) -> None:
        raw = (
            "\ufeff---\r\n"
            'title: "Architecture: Core"\r\n'
            "tags:\r\n"
            "  - system\r\n"
            '  - "中文标签"\r\n'
            "aliases: [Arch, 架构]\r\n"
            "created: 2026-01-01\r\n"
            "updated: 2026-12-29\r\n"
            "status: active\r\n"
            "---\r\n"
            "# Heading\r\nBody text.\r\n"
        )
        fm, body = parse_frontmatter(raw)
        self.assertTrue(fm.present)
        self.assertEqual(fm.title, "Architecture: Core")
        self.assertEqual(fm.tags, ("system", "中文标签"))
        self.assertEqual(fm.aliases, ("Arch", "架构"))
        self.assertEqual(fm.created, "2026-01-01")
        self.assertEqual(fm.updated, "2026-12-29")
        self.assertEqual(fm.extra.get("status"), "active")
        self.assertIn("# Heading", body)

    def test_frontmatter_eof_without_trailing_newline(self) -> None:
        raw = "---\ntitle: Minimal\ntags: []\n---"
        fm, body = parse_frontmatter(raw)
        self.assertTrue(fm.present)
        self.assertEqual(fm.title, "Minimal")
        self.assertEqual(body, "")

    def test_missing_frontmatter(self) -> None:
        fm, body = parse_frontmatter("# Plain markdown\nHello.")
        self.assertFalse(fm.present)
        self.assertIn("Hello.", body)

    def test_wikilinks_ignore_code_blocks_inline_code_comments_and_escapes(self) -> None:
        body = """
# Real Links
See [[Alpha]], [[Beta#Section|Custom Alias]], and [[中文笔记#小节|别名]].
Embed: ![[diagram.png]]
Escaped: \\[[NotALink]]
Inline code: `[[CodeLink]]` and ``[[DoubleBacktick]]``
<!-- [[CommentLink]] -->

```markdown
[[FencedBacktickLink]]
```

~~~python
x = "[[FencedTildeLink]]"
~~~
"""
        links, embeds = extract_wikilinks(body)
        targets = [l.target for l in links]
        self.assertEqual(targets, ["Alpha", "Beta", "中文笔记"])
        self.assertEqual(links[1].heading, "Section")
        self.assertEqual(links[1].alias, "Custom Alias")
        self.assertEqual(links[2].heading, "小节")
        self.assertEqual(links[2].alias, "别名")
        self.assertEqual(embeds, ["diagram.png"])

    def test_headings_excerpt_and_cjk_word_count(self) -> None:
        body = "# Top\n\nFirst paragraph with [[Alpha|Alpha Note]] and **bold**.\n\n```md\n# Fake Heading\n```\n\n## Second\n"
        self.assertEqual(extract_headings(body), ("Top", "Second"))
        excerpt = extract_excerpt(body)
        self.assertIn("First paragraph with Alpha Note and bold.", excerpt)
        self.assertEqual(count_words("Hello world 你好世界"), 6)

    def test_iso_date_validation(self) -> None:
        self.assertTrue(is_valid_iso_date("2026-12-29"))
        self.assertTrue(is_valid_iso_date("2026-12-29T06:50:00Z"))
        self.assertFalse(is_valid_iso_date("2026-02-30"))
        self.assertFalse(is_valid_iso_date("not-a-date"))
        self.assertFalse(is_valid_iso_date(None))

    def test_format_frontmatter_round_trip(self) -> None:
        fm_text = format_frontmatter(
            title="Design: Notes",
            tags=["apple", "hig"],
            aliases=["Notes UI"],
            created="2026-01-01",
            updated="2026-12-29",
        )
        rec = parse_note_text("10-notes/design.md", fm_text + "\nBody [[Index]].\n")
        self.assertEqual(rec.title, "Design: Notes")
        self.assertEqual(rec.tags, ("apple", "hig"))
        self.assertEqual(rec.aliases, ("Notes UI",))
        self.assertEqual(rec.links, ("Index",))
        self.assertEqual(rec.folder, "10-notes")


if __name__ == "__main__":
    unittest.main()
