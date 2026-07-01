#!/usr/bin/env python3
"""
资产目录系统 — 统一入口

用法:
  python catalog.py scan              # 全量扫描，生成 assets.json
  python catalog.py scan --dry-run    # 预览扫描范围
  python catalog.py serve             # 启动 Web 界面 (http://localhost:8080)
  python catalog.py watch             # watchdog 持续监控文件变更
  python catalog.py status            # 查看当前资产统计
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SCANNER_PY = os.path.join(SCRIPT_DIR, "scanner.py")
WATCHER_PY = os.path.join(SCRIPT_DIR, "watcher.py")
CONFIG_YAML = os.path.join(SCRIPT_DIR, "config.yaml")
ASSETS_JSON = os.path.join(SCRIPT_DIR, "assets.json")
ASSETS_CSV = os.path.join(SCRIPT_DIR, "assets.csv")
WEB_DIR = os.path.join(SCRIPT_DIR, "web")


def cmd_scan(args):
    """全量扫描"""
    cmd = [
        sys.executable, SCANNER_PY,
        "--config", CONFIG_YAML,
        "--scan",
        "-o", ASSETS_JSON,
        "--csv", ASSETS_CSV,
    ]
    if args.dry_run:
        cmd.append("--dry-run")
    subprocess.run(cmd, cwd=SCRIPT_DIR)


def cmd_serve(args):
    """启动 Web 界面"""
    port = args.port or 8080
    print(f"\n📡 启动 Web 界面: http://localhost:{port}/web/index.html")
    print("   按 Ctrl+C 停止\n")
    os.chdir(SCRIPT_DIR)
    # 使用 http.server
    import http.server
    handler = http.server.SimpleHTTPRequestHandler
    with http.server.HTTPServer(("", port), handler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n👋 已停止")


def cmd_watch(args):
    """启动 watchdog"""
    cmd = [
        sys.executable, WATCHER_PY,
        "--config", CONFIG_YAML,
        "--assets", ASSETS_JSON,
    ]
    if args.scan_first:
        cmd.append("--scan")
    subprocess.run(cmd, cwd=SCRIPT_DIR)


def cmd_status(args):
    """查看当前状态"""
    if os.path.isfile(ASSETS_JSON):
        with open(ASSETS_JSON, "r", encoding="utf-8") as f:
            assets = json.load(f)

        from collections import Counter
        types = Counter(a["type"] for a in assets)
        statuses = Counter(a["status"] for a in assets)

        print(f"\n📦 资产目录状态")
        print(f"   总资产: {len(assets)}")
        print(f"   项目: {types.get('project', 0)}")
        print(f"   技能: {types.get('skill', 0)}")
        print(f"   脚本: {types.get('script', 0)}")
        print(f"\n   状态分布:")
        for s, c in statuses.most_common():
            print(f"     {s}: {c}")

        mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(ASSETS_JSON)))
        print(f"\n   最后扫描: {mtime}")
    else:
        print("\n⚠️  尚未扫描，运行 'python catalog.py scan' 开始")


def main():
    parser = argparse.ArgumentParser(description="资产目录系统")
    sub = parser.add_subparsers(dest="command", help="子命令")

    p_scan = sub.add_parser("scan", help="全量扫描所有资产")
    p_scan.add_argument("--dry-run", action="store_true", help="只预览扫描范围")

    p_serve = sub.add_parser("serve", help="启动 Web 界面")
    p_serve.add_argument("--port", "-p", type=int, help="端口号 (默认 8080)")

    p_watch = sub.add_parser("watch", help="持续监控文件变更")
    p_watch.add_argument("--scan-first", action="store_true", help="先全量扫描再监控")

    sub.add_parser("status", help="查看当前资产统计")

    args = parser.parse_args()

    if args.command == "scan":
        cmd_scan(args)
    elif args.command == "serve":
        cmd_serve(args)
    elif args.command == "watch":
        cmd_watch(args)
    elif args.command == "status":
        cmd_status(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
