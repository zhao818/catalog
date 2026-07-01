#!/usr/bin/env python3
"""
资产目录 Watchdog — 监控文件变更，增量更新 assets.json

用法:
  python watcher.py                    # 持续监控
  python watcher.py --once             # 只跑一次（用于手动触发）
  python watcher.py --scan             # 先全量扫描再开始监控
"""

import argparse
import hashlib
import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Optional

import yaml

# 尝试导入 watchdog
try:
    from watchdog.observers import Observer
    from watchdog.events import FileSystemEventHandler

    HAS_WATCHDOG = True
except ImportError:
    HAS_WATCHDOG = False
    print("[WARN] watchdog 未安装，使用轮询模式 (pip install watchdog)", file=sys.stderr)


# ── 工具 ──────────────────────────────────────────────

def load_config(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def file_hash(path: str) -> str:
    """SHA256 前 12 位"""
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            h.update(f.read())
        return h.hexdigest()[:12]
    except Exception:
        return ""


def load_assets(json_path: str) -> list[dict]:
    """加载现有 assets.json"""
    if os.path.isfile(json_path):
        with open(json_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_assets(assets: list[dict], json_path: str):
    """保存 assets.json"""
    os.makedirs(os.path.dirname(json_path) or ".", exist_ok=True)
    tmp = json_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(assets, f, ensure_ascii=False, indent=2)
    os.replace(tmp, json_path)
    print(f"  💾 Updated assets.json ({len(assets)} assets)")


# ── 资产归属映射 ──────────────────────────────────────

def build_asset_map(config: dict) -> dict[str, dict]:
    """
    构建映射: 文件路径 → 所属资产信息
    返回 { normalized_file_path: { "asset_path": ..., "type": ..., "name": ... } }
    """
    asset_map = {}
    sources = config.get("scan_sources", {})
    config_dir = os.path.dirname(os.path.abspath(config.get("_config_path", "catalog/config.yaml")))

    for group_key, source_list in sources.items():
        if group_key not in ("projects", "skills", "scripts"):
            continue
        for src in source_list:
            src_path = src.get("path", "")
            asset_type = src.get("type", group_key.rstrip("s"))
            if not os.path.isabs(src_path):
                src_path = os.path.normpath(os.path.join(config_dir, src_path))
            if not os.path.exists(src_path):
                continue

            if asset_type == "project":
                # 整个目录是一个资产 — 目录下所有文件都归属于这个资产
                for root, dirs, files in os.walk(src_path):
                    # 跳过隐藏目录和 node_modules
                    dirs[:] = [d for d in dirs if not d.startswith(".") and d != "node_modules" and d != "__pycache__"]
                    for f in files:
                        fp = os.path.normpath(os.path.join(root, f))
                        asset_map[fp] = {
                            "asset_path": src_path,
                            "type": "project",
                        }
            elif asset_type == "skill":
                # 每个子目录是一个技能
                try:
                    for entry in os.listdir(src_path):
                        if entry.startswith("."):
                            continue
                        skill_dir = os.path.join(src_path, entry)
                        if os.path.isdir(skill_dir):
                            for root, dirs, files in os.walk(skill_dir):
                                dirs[:] = [d for d in dirs if not d.startswith(".")]
                                for f in files:
                                    fp = os.path.normpath(os.path.join(root, f))
                                    asset_map[fp] = {
                                        "asset_path": skill_dir,
                                        "type": "skill",
                                    }
                except PermissionError:
                    pass
            elif asset_type == "script":
                # 文件本身是资产
                try:
                    for entry in os.listdir(src_path):
                        if entry.startswith("."):
                            continue
                        fp = os.path.normpath(os.path.join(src_path, entry))
                        if os.path.isfile(fp):
                            asset_map[fp] = {
                                "asset_path": fp,
                                "type": "script",
                            }
                except PermissionError:
                    pass

    return asset_map


# ── 扫描器集成 ─────────────────────────────────────────

# 动态导入 scanner 以避免循环依赖
def _import_scanner():
    import importlib.util

    scanner_path = os.path.join(os.path.dirname(__file__), "scanner.py")
    spec = importlib.util.spec_from_file_location("scanner", scanner_path)
    scanner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scanner)
    return scanner


def rescan_asset(asset_path: str, asset_type: str, config: dict) -> Optional[dict]:
    """重新扫描单个资产"""
    scanner = _import_scanner()
    read_lines = config.get("scan", {}).get("read_head_lines", 100)
    print(f"  🔄 Re-scanning: {asset_path}")
    return scanner.scan_single_asset(asset_path, asset_type, config, read_lines)


# ── Watchdog Handler ───────────────────────────────────

class AssetEventHandler(FileSystemEventHandler):
    """文件变更 → 增量更新 assets.json"""

    def __init__(self, config: dict, asset_map: dict, json_path: str):
        self.config = config
        self.asset_map = asset_map
        self.json_path = json_path
        self.pending: dict[str, float] = {}  # asset_path → scheduled_time
        self.debounce_sec = 3.0
        self.hash_cache: dict[str, str] = {}  # file_path → last_hash

    def on_modified(self, event):
        if event.is_directory:
            return
        self._handle_change(event.src_path)

    def on_created(self, event):
        if event.is_directory:
            return
        self._handle_change(event.src_path)

    def _handle_change(self, file_path: str):
        fp = os.path.normpath(file_path)
        # 跳过临时文件和隐藏文件
        base = os.path.basename(fp)
        if base.startswith(".") or base.endswith(".tmp") or base.endswith("~"):
            return

        # 找到归属资产
        asset_info = self.asset_map.get(fp)
        if not asset_info:
            # 可能是新文件，尝试匹配父目录
            parent = os.path.dirname(fp)
            asset_info = self.asset_map.get(os.path.normpath(parent))
        if not asset_info:
            return

        # Hash 去重
        new_hash = file_hash(fp)
        old_hash = self.hash_cache.get(fp)
        if new_hash == old_hash:
            return
        self.hash_cache[fp] = new_hash

        asset_path = asset_info["asset_path"]
        now = time.time()

        # Debounce: 同一个资产在 debounce_sec 内不重复扫描
        if asset_path in self.pending:
            if now - self.pending[asset_path] < self.debounce_sec:
                # 更新时间戳但不立即触发
                self.pending[asset_path] = now
                return

        self.pending[asset_path] = now
        print(f"\n📝 Change detected: {fp}")

        # 等 debounce 窗口过后再扫描
        time.sleep(self.debounce_sec)

        # 检查是否有更新的 pending 覆盖了这次
        if self.pending.get(asset_path, 0) > now + 0.5:
            return

        # 重新扫描
        meta = rescan_asset(asset_path, asset_info["type"], self.config)
        if meta:
            # 更新 assets.json
            assets = load_assets(self.json_path)
            updated = False
            for i, a in enumerate(assets):
                if os.path.normpath(a.get("path", "")) == os.path.normpath(asset_path):
                    assets[i] = meta
                    updated = True
                    break
            if not updated:
                assets.append(meta)
            save_assets(assets, self.json_path)
        else:
            print(f"  ⚠️  Failed to scan {asset_path}")

        # 清理 pending
        self.pending.pop(asset_path, None)


# ── 轮询模式 (fallback) ────────────────────────────────

def poll_watch(config: dict, asset_map: dict, json_path: str, interval: float = 3.0):
    """轮询模式：每 interval 秒检查文件 hash"""
    print(f"[POLL] Watching with {interval}s interval...")
    hash_cache: dict[str, str] = {}
    asset_dirty: set[str] = set()

    try:
        while True:
            for file_path, asset_info in asset_map.items():
                if not os.path.isfile(file_path):
                    continue
                try:
                    new_hash = file_hash(file_path)
                except Exception:
                    continue
                old_hash = hash_cache.get(file_path)
                if new_hash != old_hash:
                    hash_cache[file_path] = new_hash
                    if old_hash is not None:  # 跳过首次
                        asset_dirty.add(asset_info["asset_path"])

            if asset_dirty:
                print(f"\n📝 {len(asset_dirty)} asset(s) changed, re-scanning...")
                assets = load_assets(json_path)
                for asset_path in list(asset_dirty):
                    asset_info = asset_map.get(asset_path) or _find_asset_info(asset_path, asset_map)
                    if asset_info:
                        meta = rescan_asset(asset_path, asset_info.get("type", "project"), config)
                        if meta:
                            updated = False
                            for i, a in enumerate(assets):
                                if os.path.normpath(a.get("path", "")) == os.path.normpath(asset_path):
                                    assets[i] = meta
                                    updated = True
                                    break
                            if not updated:
                                assets.append(meta)
                save_assets(assets, json_path)
                asset_dirty.clear()

            time.sleep(interval)
    except KeyboardInterrupt:
        print("\n👋 Watcher stopped.")


def _find_asset_info(asset_path: str, asset_map: dict) -> Optional[dict]:
    """从 asset_map 的值中找到 asset_path 对应的 info"""
    for v in asset_map.values():
        if v.get("asset_path") == asset_path:
            return v
    return None


# ── 入口 ──────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="资产目录 Watchdog")
    parser.add_argument("--config", default="catalog/config.yaml", help="配置文件路径")
    parser.add_argument("--assets", default="catalog/assets.json", help="assets.json 路径")
    parser.add_argument("--once", action="store_true", help="只跑一次检查，不持续监控")
    parser.add_argument("--scan", action="store_true", help="启动前先全量扫描")
    args = parser.parse_args()

    # 加载配置
    if not os.path.isfile(args.config):
        print(f"Config not found: {args.config}")
        sys.exit(1)
    config = load_config(args.config)
    config["_config_path"] = os.path.abspath(args.config)

    # 可选：先全量扫描
    if args.scan:
        print("🔍 Running full scan first...")
        import subprocess

        scanner_py = os.path.join(os.path.dirname(__file__), "scanner.py")
        subprocess.run(
            [
                sys.executable,
                scanner_py,
                "--config",
                args.config,
                "--scan",
                "-o",
                args.assets,
                "--csv",
                args.assets.replace(".json", ".csv"),
            ],
            cwd=os.path.dirname(os.path.abspath(__file__)),
        )

    # 构建资产映射
    print("🗺️  Building asset map...")
    asset_map = build_asset_map(config)
    print(f"  → {len(asset_map)} files mapped to {len(set(v['asset_path'] for v in asset_map.values()))} assets")

    json_path = os.path.abspath(args.assets)

    if args.once:
        # 单次检查：比较所有文件 hash
        print("🔍 One-shot check...")
        hash_cache = {}
        assets = load_assets(json_path)
        changed = False
        for file_path in list(asset_map.keys()):
            if not os.path.isfile(file_path):
                continue
            try:
                new_hash = file_hash(file_path)
            except Exception:
                continue
            if new_hash != hash_cache.get(file_path):
                hash_cache[file_path] = new_hash
                # 首次运行不标记为变化
        print("  Done.")
        return

    # 持续监控
    if HAS_WATCHDOG:
        print("🐕 Starting watchdog...")
        # 收集要监控的目录
        watch_dirs = set()
        for fp in asset_map:
            d = os.path.dirname(fp)
            if os.path.isdir(d):
                watch_dirs.add(d)

        observer = Observer()
        handler = AssetEventHandler(config, asset_map, json_path)
        for d in sorted(watch_dirs):
            if os.path.isdir(d):
                observer.schedule(handler, d, recursive=True)
                print(f"  Watching: {d}")

        observer.start()
        print(f"  ✅ Watching {len(watch_dirs)} directories. Press Ctrl+C to stop.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            observer.stop()
            print("\n👋 Watcher stopped.")
        observer.join()
    else:
        poll_watch(config, asset_map, json_path)


if __name__ == "__main__":
    main()
