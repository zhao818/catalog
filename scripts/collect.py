#!/usr/bin/env python3
"""
全平台数据采集 CLI

用法:
  python -m platforms.collectors.collect --all           # 全平台采集
  python -m platforms.collectors.collect --bilibili      # 指定平台
  python -m platforms.collectors.collect --wechat --zhihu
  python -m platforms.collectors.collect --all --no-comments  # 跳过评论
  python -m platforms.collectors.collect --summary       # 查看摘要
"""

import sys
import os

# Ensure we can import from parent package
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def get_reader(platform: str):
    """按名称获取 Reader 实例"""
    from platforms.collectors.base_reader import BaseReader
    if platform == "wechat":
        from platforms.collectors.wechat_reader import WechatReader
        return WechatReader()
    elif platform == "juejin":
        from platforms.collectors.juejin_reader import JuejinReader
        return JuejinReader()
    elif platform == "bilibili":
        from platforms.collectors.bilibili_reader import BilibiliReader
        return BilibiliReader()
    elif platform == "douyin":
        from platforms.collectors.douyin_reader import DouyinReader
        return DouyinReader()
    elif platform == "kuaishou":
        from platforms.collectors.kuaishou_reader import KuaishouReader
        return KuaishouReader()
    elif platform == "zhihu":
        from platforms.collectors.zhihu_reader import ZhihuReader
        return ZhihuReader()
    elif platform == "channels":
        from platforms.collectors.channels_reader import ChannelsReader
        return ChannelsReader()
    else:
        print(f"❌ 未知平台: {platform}")
        print(f"   可用: wechat, juejin, bilibili, douyin, kuaishou, zhihu, channels")
        return None


ALL_PLATFORMS = ["wechat", "juejin", "bilibili", "douyin", "kuaishou", "zhihu", "channels"]


def collect_platform(platform: str, with_comments: bool = True):
    """采集单个平台"""
    reader = get_reader(platform)
    if not reader:
        return 0
    try:
        records = reader.collect_all(collect_comments=with_comments)
        return len(records)
    except Exception as e:
        print(f"[{platform}] ❌ 采集失败: {e}")
        return 0


def collect_all(with_comments: bool = True):
    """采集全部平台"""
    from platforms.collectors.inventory_store import inventory_summary

    print("=" * 60)
    print("📡 全平台数据采集")
    print("=" * 60)

    results = {}
    for platform in ALL_PLATFORMS:
        print(f"\n--- {platform} ---")
        try:
            count = collect_platform(platform, with_comments=with_comments)
            results[platform] = count
        except Exception as e:
            print(f"   ❌ {e}")
            results[platform] = -1

    print("\n" + "=" * 60)
    print("📊 采集结果:")
    for p, c in results.items():
        status = f"{c} 条" if c >= 0 else "失败"
        print(f"   {p:12s}: {status}")
    print(f"   {'总计':12s}: {sum(c for c in results.values() if c > 0)} 条")
    print("=" * 60)

    # Show summary
    summary = inventory_summary()
    print(f"\n📦 库存: {summary['total_content']} 条内容, {summary['total_feedback']} 条反馈")
    print(f"   平台分布: {summary['content_by_platform']}")

    return results


def show_summary():
    """显示库存摘要"""
    from platforms.collectors.inventory_store import (
        load_inventory, load_feedback, inventory_summary,
    )

    summary = inventory_summary()
    print(f"📦 内容库存: {summary['total_content']} 条")
    for p, c in summary.get("content_by_platform", {}).items():
        print(f"   {p}: {c} 条")
    print(f"💬 反馈库存: {summary['total_feedback']} 条")
    for p, c in summary.get("feedback_by_platform", {}).items():
        print(f"   {p}: {c} 条")

    # 显示最近内容
    inv = load_inventory()
    if inv:
        print(f"\n📋 最近 10 条内容:")
        sorted_inv = sorted(inv, key=lambda r: r.get("collected_at", ""), reverse=True)
        for r in sorted_inv[:10]:
            print(f"   [{r.get('platform','?'):10s}] {r.get('title','?')[:50]}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="全平台数据采集工具")
    parser.add_argument("--all", action="store_true", help="采集全部平台")
    parser.add_argument("--no-comments", action="store_true", help="跳过评论采集")
    parser.add_argument("--summary", action="store_true", help="只显示库存摘要")

    for p in ALL_PLATFORMS:
        parser.add_argument(f"--{p}", action="store_true", help=f"只采集 {p}")

    args = parser.parse_args()

    if args.summary:
        show_summary()
        sys.exit(0)

    with_comments = not args.no_comments

    # 检查指定了哪些平台
    selected = [p for p in ALL_PLATFORMS if getattr(args, p, False)]

    if args.all or not selected:
        # 默认全平台
        collect_all(with_comments=with_comments)
    else:
        for p in selected:
            count = collect_platform(p, with_comments=with_comments)
            print(f"\n{p}: {count} 条记录")

    # 显示摘要
    show_summary()
