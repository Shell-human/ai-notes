"""Unit tests for ranked CJK search and bounded k-hop neighbor graph."""

from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

TOOLS_DIR = pathlib.Path(__file__).resolve().parent.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from ai_notes.config import VaultConfig
from ai_notes.graph import build_neighbor_graph
from ai_notes.indexer import build_index
from ai_notes.search import search_vault


class TestSearchAndGraph(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        notes_dir = self.root / "10-notes"
        notes_dir.mkdir(parents=True)
        # Create a 15-node chain + CJK note
        for i in range(15):
            nxt = f"[[Node {i + 1}]]" if i < 14 else ""
            (notes_dir / f"node-{i:02d}.md").write_text(
                f"---\ntitle: Node {i}\ntags: [graph, tier-{i % 2}]\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\n\n"
                f"# Node {i}\nConnected to {nxt}.\n",
                encoding="utf-8",
            )
        (self.root / "20-projects").mkdir(parents=True)
        (self.root / "20-projects" / "cjk.md").write_text(
            "---\ntitle: 三路合并设计\ntags: [sync, 架构]\ncreated: 2026-01-05\nupdated: 2026-01-06\n---\n\n"
            "# 同步策略\n确保视图与文件库永不静默分叉，链接 [[Node 0]]。\n",
            encoding="utf-8",
        )
        self.cfg = VaultConfig.from_root(self.root)
        self.idx = build_index(self.cfg, write=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_search_ranking_and_cjk_support(self) -> None:
        hits = search_vault(self.cfg, self.idx, "Node 3")
        self.assertTrue(hits)
        self.assertEqual(hits[0].title, "Node 3")
        self.assertIn("title", hits[0].matched_fields)

        cjk_hits = search_vault(self.cfg, self.idx, "静默分叉")
        self.assertEqual(len(cjk_hits), 1)
        self.assertEqual(cjk_hits[0].title, "三路合并设计")
        self.assertIn("静默分叉", cjk_hits[0].snippet)

        filtered = search_vault(self.cfg, self.idx, "", folder="20-projects")
        self.assertEqual([h.title for h in filtered], ["三路合并设计"])

    def test_bounded_neighbor_graph_depth_and_cap(self) -> None:
        g1 = build_neighbor_graph(self.idx, center="Node 0", depth=1, limit=40)
        node_ids_1 = {n["id"] for n in g1["nodes"]}
        self.assertEqual(node_ids_1, {"Node 0", "Node 1", "三路合并设计"})

        g2 = build_neighbor_graph(self.idx, center="Node 0", depth=2, limit=40)
        node_ids_2 = {n["id"] for n in g2["nodes"]}
        self.assertIn("Node 2", node_ids_2)
        self.assertNotIn("Node 3", node_ids_2)

        capped = build_neighbor_graph(self.idx, center="Node 0", depth=4, limit=5)
        self.assertEqual(len(capped["nodes"]), 5)
        self.assertTrue(capped["truncated"])


if __name__ == "__main__":
    unittest.main()
