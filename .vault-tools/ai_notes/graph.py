"""Bounded k-hop neighbor graph builder with folder/tag filtering."""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from .indexer import IndexBuildResult
from .models import NoteRecord


def build_neighbor_graph(
    index: IndexBuildResult,
    *,
    center: str | None = None,
    depth: int = 2,
    limit: int = 40,
    folder: str | None = None,
    tag: str | None = None,
) -> dict[str, Any]:
    """Return a bounded subgraph around a center note or highest-degree hub.

    Follows ARCHITECTURE.md: neighbor view + tag/folder filters by default,
    node cap always enforced so large vaults never attempt to render 10k nodes.
    """
    depth = max(1, min(depth, 4))
    limit = max(5, min(limit, 200))

    by_title: dict[str, NoteRecord] = {n.title: n for n in index.notes}
    by_path: dict[str, NoteRecord] = {n.path: n for n in index.notes}

    # Filter candidate nodes by folder/tag if requested
    eligible: dict[str, NoteRecord] = {}
    for note in index.notes:
        if folder and note.folder != folder:
            continue
        if tag and tag not in note.tags:
            continue
        eligible[note.title] = note

    # Build undirected adjacency for neighborhood traversal, preserving directed edges
    adj: dict[str, set[str]] = defaultdict(set)
    directed_edges: list[tuple[str, str]] = []
    for edge in index.edges:
        if edge.source in eligible and edge.target in eligible and edge.source != edge.target:
            adj[edge.source].add(edge.target)
            adj[edge.target].add(edge.source)
            directed_edges.append((edge.source, edge.target))

    # Resolve center note (accepts either title or path)
    resolved_center: str | None = None
    if center:
        if center in by_title and center in eligible:
            resolved_center = center
        elif center in by_path and by_path[center].title in eligible:
            resolved_center = by_path[center].title

    selected_order: list[tuple[str, int]] = []
    selected_set: set[str] = set()

    if resolved_center is not None:
        queue: deque[tuple[str, int]] = deque([(resolved_center, 0)])
        selected_set.add(resolved_center)
        while queue and len(selected_order) < limit:
            title, dist = queue.popleft()
            selected_order.append((title, dist))
            if dist >= depth:
                continue
            neighbors = sorted(adj.get(title, ()), key=lambda t: (-len(adj.get(t, ())), t))
            for nb in neighbors:
                if nb not in selected_set and len(selected_set) < limit:
                    selected_set.add(nb)
                    queue.append((nb, dist + 1))
    else:
        # Rank eligible notes by degree descending, then INDEX.md first, then title
        ranked = sorted(
            eligible.keys(),
            key=lambda t: (
                0 if eligible[t].path == "INDEX.md" else 1,
                -len(adj.get(t, ())),
                t.casefold(),
            ),
        )
        for idx, title in enumerate(ranked[:limit]):
            selected_order.append((title, 0 if idx == 0 else 1))
            selected_set.add(title)
        if selected_order:
            resolved_center = selected_order[0][0]

    nodes_out = []
    for title, dist in selected_order:
        note = eligible[title]
        nodes_out.append(
            {
                "id": note.title,
                "path": note.path,
                "title": note.title,
                "folder": note.folder,
                "tags": list(note.tags),
                "degree": len(adj.get(title, ())),
                "distance": dist,
                "is_center": title == resolved_center,
            }
        )

    edges_out = [
        {"from": src, "to": dst}
        for src, dst in directed_edges
        if src in selected_set and dst in selected_set
    ]

    return {
        "center": resolved_center,
        "depth": depth,
        "limit": limit,
        "total_eligible": len(eligible),
        "truncated": len(eligible) > len(selected_order),
        "nodes": nodes_out,
        "edges": edges_out,
    }
