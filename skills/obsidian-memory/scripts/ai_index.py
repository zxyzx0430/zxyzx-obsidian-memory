#!/usr/bin/env python3
"""
Zero-dependency 256-bucket IDF-weighted local indexer & searcher for Obsidian AI Long-Term Memory (v2.1).

Production algorithm:
  - doc_id  = SHA256(normalized relative posix path)[:16]
  - bucket  = SHA1(keyword UTF-8)[:2]  (256 buckets: 00.json .. ff.json)
  - weights = tags x5 | title x4 | headings x3 | path x2 | body x1
  - IDF     = log((N + 1) / (df + 1)) + 1
  - aliases = one-level synonym expansion at weight 0.65 (.ai-index/aliases.json)
  - graph   = bidirectional [[wikilinks]] (outlinks + backlinks)
  - archive = 99-归档/ excluded by default; opt-in via --include-archive
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Set, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

INDEX_VERSION = 2
BUCKET_COUNT = 256
ALIAS_WEIGHT = 0.65

WEIGHTS = {
    "tags": 5,
    "title": 4,
    "headings": 3,
    "path": 2,
    "body": 1,
}

ALWAYS_SKIP_DIRS = {
    ".git",
    ".obsidian",
    ".ai-index",
    ".trash",
    "node_modules",
    "__pycache__",
}

ARCHIVE_DIRS = {
    "99-归档",
    "归档",
    "archive",
    "archives",
    "_archive",
}

LATIN_RE = re.compile(r"[a-z0-9][a-z0-9_\-\.]{1,63}")
CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
INLINE_TAG_RE = re.compile(r"(?<!\w)#([A-Za-z0-9_\-/\u4e00-\u9fff]+)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)
WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|[^\]]+)?\]\]")


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def tokenize(text: str) -> List[str]:
    """Shared normalization & tokenization for both indexing and query."""
    if not text:
        return []
    lowered = normalize_text(text)
    tokens: List[str] = []
    tokens.extend(LATIN_RE.findall(lowered))
    for run in CJK_RUN_RE.findall(lowered):
        n = len(run)
        if n == 1:
            tokens.append(run)
        else:
            for i in range(n - 1):
                tokens.append(run[i : i + 2])
            if n <= 4:
                tokens.append(run)
    return tokens


def stable_doc_id(rel_posix: str) -> str:
    norm = rel_posix.replace("\\", "/").strip().lower()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def bucket_id(token: str) -> str:
    return hashlib.sha1(token.encode("utf-8")).hexdigest()[:2]


def parse_frontmatter(content: str) -> Tuple[Dict[str, object], str]:
    meta: Dict[str, object] = {"tags": []}
    if not content.startswith("---"):
        return meta, content

    lines = content.splitlines()
    end_idx = None
    for idx in range(1, min(len(lines), 80)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return meta, content

    tags: List[str] = []
    in_tags_list = False
    for line in lines[1:end_idx]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("tags:"):
            rest = stripped[len("tags:") :].strip()
            if rest.startswith("[") and rest.endswith("]"):
                for item in rest[1:-1].split(","):
                    cleaned = item.strip().strip("'\"#")
                    if cleaned:
                        tags.append(cleaned)
                in_tags_list = False
            elif rest:
                for item in re.split(r"[,\s]+", rest):
                    cleaned = item.strip().strip("'\"#")
                    if cleaned:
                        tags.append(cleaned)
                in_tags_list = False
            else:
                in_tags_list = True
        elif in_tags_list:
            if stripped.startswith("- "):
                cleaned = stripped[2:].strip().strip("'\"#")
                if cleaned:
                    tags.append(cleaned)
            else:
                in_tags_list = False
                if ":" in stripped:
                    k, v = stripped.split(":", 1)
                    meta[k.strip()] = v.strip().strip("'\"")
        elif ":" in stripped:
            k, v = stripped.split(":", 1)
            meta[k.strip()] = v.strip().strip("'\"")

    meta["tags"] = tags
    body = "\n".join(lines[end_idx + 1 :])
    return meta, body


def is_archived_path(rel_parts: Tuple[str, ...]) -> bool:
    lower_set = {d.lower() for d in ARCHIVE_DIRS}
    return any(part.lower() in lower_set for part in rel_parts[:-1])


def iter_markdown_files(vault: Path) -> Iterable[Tuple[Path, str, bool]]:
    for root, dirs, files in os.walk(vault):
        dirs[:] = sorted(d for d in dirs if d not in ALWAYS_SKIP_DIRS)
        for fname in sorted(files):
            if not fname.lower().endswith(".md"):
                continue
            full_path = Path(root) / fname
            rel_path = full_path.relative_to(vault)
            yield full_path, rel_path.as_posix(), is_archived_path(rel_path.parts)


def make_snippet(body: str, max_len: int = 160) -> str:
    lines = []
    for raw in body.splitlines():
        s = raw.strip()
        if not s or s.startswith("#") or s.startswith(">"):
            continue
        lines.append(s)
        if len(" ".join(lines)) >= max_len:
            break
    text = re.sub(r"\s+", " ", " ".join(lines)).strip()
    return (text[: max_len - 1] + "...") if len(text) > max_len else text


def load_aliases(vault: Path) -> Dict[str, List[str]]:
    alias_file = vault / ".ai-index" / "aliases.json"
    if not alias_file.is_file():
        return {}
    try:
        raw = json.loads(alias_file.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {
                normalize_text(str(k)): [normalize_text(str(x)) for x in v]
                for k, v in raw.items()
                if isinstance(v, list)
            }
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def expand_query_with_aliases(query: str, aliases: Dict[str, List[str]]) -> Tuple[List[str], List[str]]:
    """One-level synonym expansion on exact query words; returns (primary_tokens, alias_tokens)."""
    primary = list(dict.fromkeys(tokenize(query)))
    q_words = set(normalize_text(query).split())
    expanded_terms: List[str] = []

    for canon, syns in aliases.items():
        group = [canon] + syns
        if any(term and term in q_words for term in group):
            for term in group:
                expanded_terms.extend(tokenize(term))

    primary_set = set(primary)
    alias_tokens = [t for t in dict.fromkeys(expanded_terms) if t not in primary_set]
    return primary, alias_tokens


def build_index(vault: Path) -> Dict[str, object]:
    """Build 256-bucket SHA1 inverted index + stable SHA256 doc_ids + bidirectional wikilinks."""
    vault = vault.resolve()
    if not vault.is_dir():
        raise FileNotFoundError(f"Vault directory not found: {vault}")

    index_dir = vault / ".ai-index"
    buckets_dir = index_dir / "buckets"
    buckets_dir.mkdir(parents=True, exist_ok=True)

    for old_file in buckets_dir.glob("*.json"):
        old_file.unlink()

    docs_by_id: Dict[str, Dict[str, object]] = {}
    docs_list: List[Dict[str, object]] = []
    buckets: Dict[str, Dict[str, List[List[object]]]] = defaultdict(lambda: defaultdict(list))
    unique_tokens: Set[str] = set()
    archived_count = 0

    name_to_path: Dict[str, str] = {}
    path_to_id: Dict[str, str] = {}
    raw_outlinks: Dict[str, List[str]] = {}

    for full_path, rel_posix, archived in iter_markdown_files(vault):
        try:
            raw = full_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        fm, body = parse_frontmatter(raw)
        fm_tags = fm.get("tags", [])
        inline_tags = INLINE_TAG_RE.findall(body)
        all_tags = list(dict.fromkeys(list(fm_tags) + inline_tags))

        headings: List[str] = []
        h1_title = ""
        for level, text in HEADING_RE.findall(body):
            clean_h = text.strip()
            if level == "#" and not h1_title:
                h1_title = clean_h
            headings.append(clean_h)

        title = h1_title or full_path.stem
        doc_id = stable_doc_id(rel_posix)
        if archived:
            archived_count += 1

        raw_outlinks[doc_id] = [m.strip() for m in WIKILINK_RE.findall(body) if m.strip()]
        rel_no_ext = rel_posix[:-3] if rel_posix.lower().endswith(".md") else rel_posix
        name_to_path[full_path.stem.lower()] = rel_posix
        name_to_path[rel_no_ext.lower()] = rel_posix
        path_to_id[rel_posix] = doc_id

        doc_obj: Dict[str, object] = {
            "id": doc_id,
            "path": rel_posix,
            "title": title,
            "tags": all_tags[:20],
            "headings": headings[:12],
            "archived": archived,
            "updated": fm.get("updated", ""),
            "snippet": make_snippet(body),
            "outlinks": [],
            "backlinks": [],
        }
        docs_by_id[doc_id] = doc_obj
        docs_list.append(doc_obj)

        doc_scores: Dict[str, int] = defaultdict(int)

        def add_tokens(toks: Iterable[str], weight: int, cap: int) -> None:
            counts: Dict[str, int] = defaultdict(int)
            for t in toks:
                if counts[t] < cap:
                    counts[t] += 1
                    doc_scores[t] += weight

        add_tokens(tokenize(" ".join(all_tags)), WEIGHTS["tags"], cap=2)
        add_tokens(tokenize(f"{full_path.stem} {title}"), WEIGHTS["title"], cap=2)
        add_tokens(tokenize(" ".join(headings)), WEIGHTS["headings"], cap=2)
        add_tokens(tokenize(rel_posix), WEIGHTS["path"], cap=2)
        add_tokens(tokenize(body), WEIGHTS["body"], cap=5)

        for tok, score in doc_scores.items():
            unique_tokens.add(tok)
            buckets[bucket_id(tok)][tok].append([doc_id, score])

    # Resolve bidirectional [[wikilinks]]
    for src_id, links in raw_outlinks.items():
        src_doc = docs_by_id[src_id]
        src_path = str(src_doc["path"])
        resolved_out: List[str] = []
        for target in links:
            key = target.strip().lower()
            if key.endswith(".md"):
                key = key[:-3]
            target_path = name_to_path.get(key)
            if target_path and target_path != src_path and target_path not in resolved_out:
                resolved_out.append(target_path)
                target_doc = docs_by_id[path_to_id[target_path]]
                if src_path not in target_doc["backlinks"]:
                    target_doc["backlinks"].append(src_path)
        src_doc["outlinks"] = resolved_out

    for b_hex, postings in buckets.items():
        for tok in postings:
            postings[tok].sort(key=lambda pair: pair[1], reverse=True)
        (buckets_dir / f"{b_hex}.json").write_text(
            json.dumps(postings, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )

    with (index_dir / "docs.jsonl").open("w", encoding="utf-8") as fh:
        for d in docs_list:
            fh.write(json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n")

    meta = {
        "version": INDEX_VERSION,
        "built_at": datetime.now(timezone.utc).isoformat(),
        "document_count": len(docs_list),
        "active_count": len(docs_list) - archived_count,
        "archived_count": archived_count,
        "markdown_count": len(docs_list),
        "unique_keywords": len(unique_tokens),
        "bucket_count": BUCKET_COUNT,
        "active_buckets": len(buckets),
        "alias_weight": ALIAS_WEIGHT,
        "idf_formula": "log((N + 1) / (df + 1)) + 1",
        "weights": WEIGHTS,
    }
    (index_dir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return meta


def load_docs_map(index_dir: Path) -> Dict[str, Dict[str, object]]:
    jsonl_file = index_dir / "docs.jsonl"
    if not jsonl_file.is_file():
        raise FileNotFoundError(
            f"Index not found at {index_dir}. Run `python scripts/memory_cli.py build` first."
        )
    docs_map: Dict[str, Dict[str, object]] = {}
    with jsonl_file.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            docs_map[str(d["id"])] = d
    return docs_map


def search_index(
    vault: Path,
    query: str,
    top_k: int = 5,
    include_archive: bool = False,
) -> List[Dict[str, object]]:
    """Search 256-bucket index using IDF = log((N+1)/(df+1)) + 1 and 0.65 alias weight."""
    vault = vault.resolve()
    index_dir = vault / ".ai-index"
    buckets_dir = index_dir / "buckets"

    docs_map = load_docs_map(index_dir)
    total_docs = max(len(docs_map), 1)
    aliases = load_aliases(vault)
    primary_tokens, alias_tokens = expand_query_with_aliases(query, aliases)
    if not (primary_tokens or alias_tokens):
        return []

    needed_buckets: Dict[str, List[Tuple[str, float]]] = defaultdict(list)
    for tok in primary_tokens:
        needed_buckets[bucket_id(tok)].append((tok, 1.0))
    for tok in alias_tokens:
        needed_buckets[bucket_id(tok)].append((tok, ALIAS_WEIGHT))

    scores: Dict[str, float] = defaultdict(float)
    matched_primary: Dict[str, Set[str]] = defaultdict(set)

    for b_hex, tok_weights in needed_buckets.items():
        b_path = buckets_dir / f"{b_hex}.json"
        if not b_path.is_file():
            continue
        postings = json.loads(b_path.read_text(encoding="utf-8"))
        for tok, mult in tok_weights:
            hit_list = postings.get(tok, [])
            if not hit_list:
                continue
            df = len(hit_list)
            idf = math.log((total_docs + 1) / (df + 1)) + 1.0
            for doc_id, field_score in hit_list:
                doc_key = str(doc_id)
                scores[doc_key] += field_score * idf * mult
                if mult >= 1.0:
                    matched_primary[doc_key].add(tok)

    ranked = []
    for doc_key, total_score in scores.items():
        doc = docs_map.get(doc_key)
        if not doc:
            continue
        if doc.get("archived") and not include_archive:
            continue
        coverage_bonus = len(matched_primary[doc_key]) * 3.0
        ranked.append((round(total_score + coverage_bonus, 2), doc))

    ranked.sort(key=lambda item: item[0], reverse=True)

    results = []
    for final_score, doc in ranked[:top_k]:
        neighbors = list(dict.fromkeys(list(doc.get("outlinks", [])) + list(doc.get("backlinks", []))))
        results.append(
            {
                "score": final_score,
                "id": doc["id"],
                "path": doc["path"],
                "title": doc["title"],
                "tags": doc["tags"],
                "archived": doc["archived"],
                "related": neighbors[:6],
                "snippet": doc["snippet"],
            }
        )
    return results


def read_stats(vault: Path) -> Dict[str, object]:
    meta_file = vault.resolve() / ".ai-index" / "meta.json"
    if not meta_file.is_file():
        raise FileNotFoundError(f"meta.json not found in {vault / '.ai-index'}")
    return json.loads(meta_file.read_text(encoding="utf-8"))


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Obsidian AI Long-Term Memory — 256-bucket IDF local index (v2.1)"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_build = sub.add_parser("build", help="Build or rebuild .ai-index for a vault")
    p_build.add_argument("vault", help="Path to Obsidian vault directory")

    p_search = sub.add_parser("search", help="Search .ai-index without scanning full vault")
    p_search.add_argument("vault", help="Path to Obsidian vault directory")
    p_search.add_argument("query", help="Search keywords (Chinese or English)")
    p_search.add_argument("--top", type=int, default=5)
    p_search.add_argument("--include-archive", action="store_true")
    p_search.add_argument("--json", action="store_true")

    p_stats = sub.add_parser("stats", help="Show .ai-index/meta.json statistics")
    p_stats.add_argument("vault", help="Path to Obsidian vault directory")

    args = parser.parse_args(argv)
    if args.cmd == "build":
        print(json.dumps(build_index(Path(args.vault)), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "search":
        results = search_index(
            Path(args.vault), args.query, top_k=args.top, include_archive=args.include_archive
        )
        if args.json:
            print(json.dumps(results, ensure_ascii=False, indent=2))
        elif not results:
            print("未命中任何活跃笔记（可尝试换词或加 --include-archive 查归档）。")
        else:
            for idx, item in enumerate(results, 1):
                tags_str = f"  [{', '.join(item['tags'][:5])}]" if item["tags"] else ""
                print(f"{idx}. [{item['score']}分] {item['path']} — {item['title']}{tags_str}")
                if item["related"]:
                    print(f"   关联双链: {', '.join(item['related'])}")
                if item["snippet"]:
                    print(f"   {item['snippet']}")
        return 0
    if args.cmd == "stats":
        print(json.dumps(read_stats(Path(args.vault)), ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
