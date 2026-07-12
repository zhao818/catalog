#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
memory_index.py — 将 ~/claude-memory 下的 markdown 文件索引到 Mnemosyne
用法:
  python memory_index.py                    # 全量索引
  python memory_index.py --incremental      # 增量索引
  python memory_index.py --query "关键词"    # 语义搜索
  python memory_index.py --sleep            # 手动 consolidation
  python memory_index.py --watch            # 监听文件变更
"""
import os
os.environ["MNEMOSYNE_EMBEDDING_MODEL"] = "BAAI/bge-small-en"

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

from mnemosyne import Mnemosyne

MEMORY_ROOT = Path(os.environ.get("CLAUDE_MEMORY_ROOT", Path.home() / "claude-memory"))
DB_PATH = Path(os.environ.get("MNEMOSYNE_DB", Path.home() / ".mnemosyne" / "memory.db"))
STATE_FILE = DB_PATH.parent / "index_state.json"

# 需要索引的目录
INCLUDE_DIRS = [
    "global/tools",
    "global/workflows",
    "global/feedback",
    "pitfalls",
    "projects",
    "people",
    "session",
]

EXCLUDE_PATTERNS = [".git", "__pycache__", ".venv", "node_modules"]


def should_index(path: Path) -> bool:
    if path.suffix.lower() not in {".md", ".markdown"}:
        return False
    for excl in EXCLUDE_PATTERNS:
        if excl in path.parts:
            return False
    rel = path.relative_to(MEMORY_ROOT)
    return any(str(rel).startswith(d) for d in INCLUDE_DIRS)


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {}


def save_state(state: dict):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def extract_front_matter(content: str) -> tuple[dict, str]:
    """提取 front matter，返回 (metadata, body)"""
    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) >= 3:
            try:
                meta = json.loads(parts[1]) if parts[1].strip().startswith("{") else {}
                if not meta:
                    import yaml
                    meta = yaml.safe_load(parts[1]) or {}
                return meta, parts[2].strip()
            except Exception:
                pass
    return {}, content


def index_files(mnemo: Mnemosyne, incremental: bool = False):
    state = load_state() if incremental else {}
    files = list(MEMORY_ROOT.rglob("*.md"))
    files = [f for f in files if should_index(f)]

    print(f"发现 {len(files)} 个 markdown 文件")
    new_count = 0
    updated_count = 0

    for f in files:
        rel = f.relative_to(MEMORY_ROOT)
        h = file_hash(f)
        if incremental and state.get(str(rel)) == h:
            continue

        content = f.read_text(encoding="utf-8")
        meta, body = extract_front_matter(content)

        # 构建记忆内容
        title = meta.get("name") or meta.get("title") or rel.stem
        desc = meta.get("description") or body[:200]
        tags = meta.get("tags", [])
        if isinstance(tags, str):
            tags = [tags]

        memory_content = f"# {title}\n\n{desc}\n\n{body[:3000]}"

        # 存入 Mnemosyne
        mnemo.remember(
            content=memory_content,
            importance=0.5,
            metadata={
                "source": str(rel),
                "title": title,
                "hash": h,
                "tags": tags + [str(rel.parent)],
            },
        )

        state[str(rel)] = h
        if str(rel) in state:
            updated_count += 1
        else:
            new_count += 1

        if (new_count + updated_count) % 50 == 0:
            print(f"  已处理 {new_count + updated_count}/{len(files)}...")

    save_state(state)
    print(f"✅ 完成：新增 {new_count}，更新 {updated_count}，跳过 {len(files) - new_count - updated_count}")


def search(mnemo: Mnemosyne, query: str, top_k: int = 10):
    print(f"🔍 搜索: {query}")
    results = mnemo.recall(query, top_k=top_k)
    for i, r in enumerate(results, 1):
        content = r.get("content", "")
        source = r.get("source", "unknown")
        score = r.get("score", 0)
        title = ""
        for line in content.split("\n"):
            if line.startswith("# "):
                title = line[2:].strip()
                break
        preview = content[:200].replace("\n", " ")
        print(f"\n  {i}. [{score:.3f}] {title or 'untitled'} (src: {source})")
        print(f"     {preview}...")


def main():
    parser = argparse.ArgumentParser(description="Mnemosyne 记忆索引工具")
    parser.add_argument("--incremental", action="store_true", help="增量索引")
    parser.add_argument("--query", type=str, help="语义搜索查询")
    parser.add_argument("--sleep", action="store_true", help="手动 consolidation")
    parser.add_argument("--watch", action="store_true", help="监听文件变更并自动增量索引")
    parser.add_argument("--limit", type=int, default=10, help="搜索结果数")
    args = parser.parse_args()

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    mnemo = Mnemosyne(db_path=str(DB_PATH))

    if args.query:
        search(mnemo, args.query, top_k=args.limit)
    elif args.sleep:
        print("💤 执行 consolidation...")
        mnemo.sleep()
        print("✅ 完成")
    elif args.watch:
        print(f"👀 监听 {MEMORY_ROOT} 变更...")
        try:
            while True:
                index_files(mnemo, incremental=True)
                time.sleep(10)
        except KeyboardInterrupt:
            print("\n👋 停止监听")
    else:
        index_files(mnemo, incremental=args.incremental)


if __name__ == "__main__":
    main()