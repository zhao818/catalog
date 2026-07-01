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
import urllib.parse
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


def cmd_search(args):
    """检索现有资产"""
    if not os.path.isfile(ASSETS_JSON):
        print("⚠️  尚未扫描，运行 'python catalog.py scan' 先")
        return
    with open(ASSETS_JSON, "r", encoding="utf-8") as f:
        assets = json.load(f)
    query = args.keywords
    if not query:
        print("用法: python catalog.py search <关键词>")
        return
    import re
    raw_kw = [k.lower() for k in re.split(r'[\s,，、。]+', query) if k]
    keywords = list(raw_kw)
    for k in raw_kw:
        if re.search(r'[\u4e00-\u9fff]', k) and len(k) > 1:
            keywords.extend(list(k))
    results = []
    for a in assets:
        score = 0
        reasons = []
        for tag in (a.get("tags") or []):
            for kw in keywords:
                if kw in tag.lower():
                    score += 10
                    reasons.append(f"tag:{tag}")
        name = (a.get("name") or "").lower()
        for kw in keywords:
            if kw in name:
                score += 8
                reasons.append("name")
        desc = " ".join([a.get("summary",""), a.get("description",""), a.get("purpose",""), a.get("use_case","")]).lower()
        for kw in keywords:
            if kw in desc:
                score += 3
                reasons.append("desc")
        if score > 0:
            results.append({"score": score, "reasons": list(set(reasons)), "asset": a})
    results.sort(key=lambda r: r["score"], reverse=True)
    top = results[:args.limit]
    if not top:
        print(f"\n🔍 未找到匹配 '{query}' 的资产")
        return
    print(f"\n🔍 '{query}' — {len(results)} 匹配, Top {len(top)}:\n")
    for i, r in enumerate(top, 1):
        a = r["asset"]
        print(f"  #{i}  [{a['type']:>7}] {a['name']}   (评分:{r['score']})")
        print(f"       {a.get('summary','—')[:100]}")
        if a.get("entry_file"):
            print(f"       📄 {a['entry_file']}")
        if a.get("how_to_run"):
            print(f"       ▶ {a['how_to_run'].replace(chr(10),' | ')[:120]}")
        print()


def cmd_external_search(args):
    """搜索外部平台（GitHub等）找现成项目"""
    import urllib.request
    query = args.keywords
    print(f"\n🌐 外部搜索: GitHub — '{query}'\n")
    try:
        url = f"https://api.github.com/search/repositories?q={urllib.parse.quote(query)}&sort=stars&order=desc&per_page=5"
        req = urllib.request.Request(url, headers={"Accept": "application/vnd.github.v3+json", "User-Agent": "catalog"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
        items = data.get("items", [])[:5]
        if not items:
            print("  未找到匹配的仓库\n")
            return
        for i, item in enumerate(items, 1):
            stars = item.get("stargazers_count", 0)
            desc = (item.get("description") or "")[:100]
            lang = item.get("language") or "?"
            print(f"  #{i}  ⭐{stars}  [{lang}] {item['full_name']}")
            print(f"       {desc}")
            print(f"       git clone {item['clone_url']}")
            print()
        print(f"  以上来自 GitHub，可 clone 到 H:\\projects\\ 后收入 catalog\n")
    except Exception as e:
        print(f"  GitHub 搜索失败: {e}\n")


def main():
    parser = argparse.ArgumentParser(description="资产目录系统")
    sub = parser.add_subparsers(dest="command", help="子命令")

    p_scan = sub.add_parser("scan", help="全量扫描所有资产")
    p_scan.add_argument("--dry-run", action="store_true", help="只预览扫描范围")

    p_serve = sub.add_parser("serve", help="启动 Web 界面")
    p_serve.add_argument("--port", "-p", type=int, help="端口号 (默认 8080)")

    p_watch = sub.add_parser("watch", help="持续监控文件变更")
    p_watch.add_argument("--scan-first", action="store_true", help="先全量扫描再监控")

    p_search = sub.add_parser("search", help="检索现有资产（写代码前先查）")
    p_search.add_argument("keywords", help="搜索关键词")
    p_search.add_argument("--limit", "-n", type=int, default=5, help="返回数量 (默认5)")
    p_search.add_argument("--local-only", action="store_true", help="仅本地搜索，不查外部平台")

    sub.add_parser("status", help="查看当前资产统计")

    args = parser.parse_args()

    if args.command == "scan":
        cmd_scan(args)
    elif args.command == "serve":
        cmd_serve(args)
    elif args.command == "watch":
        cmd_watch(args)
    elif args.command == "search":
        cmd_search(args)
        if not args.local_only:
            cmd_external_search(args)
    elif args.command == "status":
        cmd_status(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
