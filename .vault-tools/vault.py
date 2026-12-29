#!/usr/bin/env python3
"""Vault maintenance: build search/graph index, validate notes.
Scales to 100k notes: single pass, hash-cached incremental index."""
import hashlib, json, pathlib, re, sys, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
INDEX = ROOT / ".vault-index.json"
SKIP = {".git", ".vault-tools", ".obsidian", "90-templates"}
FM = re.compile(r"^---\n(.*?)\n---\n", re.S)
LINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")

def notes():
    for p in sorted(ROOT.rglob("*.md")):
        if any(part in SKIP for part in p.relative_to(ROOT).parts) or p.name.startswith("README") or p.name == "LICENSE":
            continue
        yield p

def parse(p):
    text = p.read_text(encoding="utf-8", errors="replace")
    meta = {}
    m = FM.match(text)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
    title = meta.get("title") or p.stem
    tags = [t.strip() for t in meta.get("tags", "[]").strip("[]").split(",") if t.strip()]
    return {"path": str(p.relative_to(ROOT)), "title": title, "tags": tags,
            "links": sorted(set(LINK.findall(re.sub(r"`[^`]*`", "", text)))),
            "hash": hashlib.sha256(text.encode()).hexdigest()[:16],
            "chars": len(text)}

def build():
    t0 = time.time()
    old = {}
    if INDEX.exists():
        try: old = {n["path"]: n for n in json.loads(INDEX.read_text())["notes"]}
        except Exception: old = {}
    out, changed = [], 0
    for p in notes():
        rel = str(p.relative_to(ROOT))
        h = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        if rel in old and old[rel]["hash"] == h:
            out.append(old[rel])
        else:
            out.append(parse(p)); changed += 1
    titles = {n["title"] for n in out}
    real = [n for n in out if n["path"] != "README.md"]
    edges = [{"from": n["title"], "to": l} for n in real for l in n["links"] if l in titles]
    broken = [{"from": n["title"], "to": l} for n in real for l in n["links"] if l not in titles]
    INDEX.write_text(json.dumps({"built_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "count": len(out), "notes": out, "edges": edges, "broken_links": broken},
        ensure_ascii=False, indent=1))
    print(f"indexed {len(out)} notes ({changed} changed), {len(edges)} edges, "
          f"{len(broken)} broken links, {time.time()-t0:.2f}s")
    return broken

def validate():
    problems = []
    seen = {}
    for p in notes():
        n = parse(p)
        if n["title"] in seen: problems.append(f"duplicate title {n['title']}: {seen[n['title']]} & {n['path']}")
        seen[n["title"]] = n["path"]
        if p.name not in ("README.md",) and not FM.match(p.read_text(encoding='utf-8', errors='replace')):
            problems.append(f"missing frontmatter: {n['path']}")
    broken = build()
    for b in broken: problems.append(f"broken link [[{b['to']}]] in {b['from']}")
    print("\n".join(problems) if problems else "validate OK")
    return 1 if problems else 0

def manifest():
    """Write .vault-manifest.json: per-note hash = three-way merge base."""
    data = {n["path"]: {"title": n["title"], "hash": n["hash"]} for n in (parse(p) for p in notes())}
    (ROOT / ".vault-manifest.json").write_text(json.dumps(
        {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "notes": data},
        ensure_ascii=False, indent=1))
    print(f"manifest: {len(data)} notes")
    return data

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    if cmd == "validate": sys.exit(validate())
    elif cmd == "manifest": manifest()
    else: build()
