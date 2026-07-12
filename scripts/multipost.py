#!/usr/bin/env python3
"""
MultiPost MCP 发布脚本
用法:
  python multipost.py "标题" content.html --tags "AI,健康" --platforms zhihu,juejin,csdn
  python multipost.py "标题" content.md --tags "AI" --platforms all
  python multipost.py "标题" content.html --auto-submit  # 直接发布
"""
import argparse
import json
import sys
import requests

MCP_URL = "http://127.0.0.1:19528/mcp"
MCP_TOKEN = "mp-YYV09zziXdLbcqi4uU1RTPOq1su2mQxv"

PLATFORM_ACCOUNTS = {
    "zhihu": "53ea2097-1f28-433a-9318-76742d46339b",
    "juejin": "27570d5b-5e8d-4d77-b0d0-2bad823e1de7",
    "csdn": "83d35a93-b8af-4a77-8d9f-033f956ff324",
    "oschina": "18b0e57d-1d7a-4b28-a8e0-8b1ed4f1070b",
    "weibo": "f4100ed1-a522-4ba3-8874-d3cafafb3686",
    "zsxq": "a6a296eb-7d7c-4e99-b0a8-87b2fec4a851",
    "bilibili": "9fcbd726-5ca3-454b-8131-f76320ecd360",
    "douyin": "03f814cc-5092-4a7f-80dd-51bfb2a52b28",
    "kuaishou": "c787a4ce-0567-4b77-870c-1f20b0de6378",
    "weixinchannel": "423e4ac3-7ffa-482b-9993-3b42d0b9c948",
    "xiaohongshu": "a055530a-b3f4-4f53-8f89-64c3bc3e5853",
}

DEFAULT_ARTICLE_PLATFORMS = ["zhihu", "juejin", "csdn", "oschina", "weibo", "zsxq"]
DEFAULT_VIDEO_PLATFORMS = ["bilibili", "douyin", "kuaishou", "weixinchannel"]

HEADERS = {
    "Authorization": f"Bearer {MCP_TOKEN}",
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}

def mcp_call(method, params):
    payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": method, "arguments": params}}
    r = requests.post(MCP_URL, headers=HEADERS, json=payload, timeout=30)
    r.raise_for_status()
    data = r.json()
    if "error" in data:
        raise RuntimeError(f"MCP error: {data['error']}")
    return json.loads(data["result"]["content"][0]["text"])

def read_content(path):
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    if path.endswith(".md"):
        import markdown
        content = markdown.markdown(content, extensions=["tables", "fenced_code"])
    return content

def main():
    parser = argparse.ArgumentParser(description="MultiPost MCP 发布文章/视频")
    parser.add_argument("title", help="标题")
    parser.add_argument("content_file", help="内容文件路径")
    parser.add_argument("--tags", default="", help="标签，逗号分隔")
    parser.add_argument("--platforms", default="article", help="平台列表，逗号分隔；或 article/video/all")
    parser.add_argument("--type", choices=["article", "video"], default="article", help="内容类型")
    parser.add_argument("--auto-submit", action="store_true", help="直接发布，不只存草稿")
    parser.add_argument("--cover", default="", help="封面图 URL（视频/动态用）")
    args = parser.parse_args()

    # 解析平台
    if args.platforms == "article":
        platforms = DEFAULT_ARTICLE_PLATFORMS
    elif args.platforms == "video":
        platforms = DEFAULT_VIDEO_PLATFORMS
    elif args.platforms == "all":
        platforms = list(PLATFORM_ACCOUNTS.keys())
    else:
        platforms = [p.strip() for p in args.platforms.split(",")]

    account_ids = [PLATFORM_ACCOUNTS[p] for p in platforms if p in PLATFORM_ACCOUNTS]
    if not account_ids:
        print("错误：未找到有效平台账号", file=sys.stderr)
        sys.exit(1)

    html_content = read_content(args.content_file)
    tags = [t.strip() for t in args.tags.split(",") if t.strip()]

    content_type = "ARTICLE" if args.type == "article" else "VIDEO"
    data = {
        "title": args.title,
        "htmlContent": html_content,
        "tags": tags,
    }
    if args.type == "video":
        data["content"] = html_content  # 视频描述
        if args.cover:
            data["cover"] = args.cover

    print(f"📤 发布到 {len(account_ids)} 个平台: {', '.join(platforms)}")
    print(f"   类型: {content_type}, autoSubmit: {args.auto_submit}")

    try:
        result = mcp_call("create_publish", {
            "contentType": content_type,
            "accountIds": account_ids,
            "data": data,
            "autoSubmit": args.auto_submit,
        })
        task_id = result["status"]["taskId"]
        group_id = result["groupId"]
        print(f"✅ 创建成功")
        print(f"   任务 ID: {task_id}")
        print(f"   组 ID: {group_id}")
        print(f"   状态: {result['status']['status']}")
        print(f"\n💡 在 MultiPost Desktop 客户端查看草稿，或运行:")
        print(f"   python multipost.py --status {task_id}")
    except Exception as e:
        print(f"❌ 失败: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()