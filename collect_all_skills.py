#!/usr/bin/env python3
"""
全智能体技能收集器
从 Hermes / Claude / Reasonix / Composio 收集所有技能，合并写入 assets.json
"""

import json
import os
import re
import ssl
import sys
import urllib.request
from pathlib import Path
from datetime import datetime

HOME = Path.home()
CATALOG_DIR = Path(__file__).parent
ASSETS_FILE = CATALOG_DIR / "assets.json"
COMPOSIO_MCP = CATALOG_DIR.parent / ".claude" / "composio-mcp.json"


# ── 工具函数 ──────────────────────────────────────────

def read_text(path, n=None):
    """读取文本文件前 n 行"""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            if n:
                lines = [f.readline() for _ in range(n)]
                return "".join(lines)
            return f.read()
    except Exception:
        return ""


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


# ── 1. Hermes 技能收集 ────────────────────────────────

def collect_hermes_skills():
    """扫描 Hermes 25 个技能类别，每个类别下的子技能"""
    skills_dir = HOME / ".hermes" / "skills"
    if not skills_dir.exists():
        print("  ⚠️ Hermes skills 目录不存在")
        return []

    assets = []
    for cat_dir in sorted(skills_dir.iterdir()):
        if not cat_dir.is_dir():
            continue
        cat_name = cat_dir.name

        desc_file = cat_dir / "DESCRIPTION.md"
        cat_desc = ""
        if desc_file.exists():
            cat_desc = read_text(desc_file, 5).strip()

        sub_skills = []
        for item in sorted(cat_dir.iterdir()):
            if item.is_dir():
                skill_md = item / "SKILL.md"
                skill_desc = ""
                if skill_md.exists():
                    skill_desc = read_text(skill_md, 10).strip()
                    for line in skill_desc.split("\n"):
                        line = line.strip()
                        if line and not line.startswith("#") and not line.startswith("---"):
                            skill_desc = line[:200]
                            break
                sub_skills.append({"name": item.name, "path": str(item),
                                   "summary": skill_desc or f"Hermes {cat_name}/{item.name}"})
            elif item.suffix == ".md" and item.name != "DESCRIPTION.md":
                content = read_text(item, 10).strip()
                summary = ""
                for line in content.split("\n"):
                    line = line.strip()
                    if line and not line.startswith("#") and not line.startswith("---"):
                        summary = line[:200]
                        break
                sub_skills.append({"name": item.stem, "path": str(item),
                                   "summary": summary or f"Hermes {cat_name}/{item.stem}"})

        for sk in sub_skills:
            assets.append({
                "type": "skill", "name": sk["name"], "path": sk["path"],
                "belongs_to": "hermes", "project": f"hermes-skills/{cat_name}",
                "summary": sk["summary"], "category": f"Hermes/{cat_name}",
                "status": "active", "tags": ["hermes", cat_name, "agent-skill"],
                "source_agent": "hermes", "_collected": datetime.now().isoformat(),
            })

        if not sub_skills:
            assets.append({
                "type": "skill", "name": cat_name, "path": str(cat_dir),
                "belongs_to": "hermes", "project": f"hermes-skills/{cat_name}",
                "summary": cat_desc or f"Hermes 技能类别: {cat_name}",
                "category": f"Hermes/{cat_name}", "status": "active",
                "tags": ["hermes", cat_name, "agent-skill"],
                "source_agent": "hermes", "_collected": datetime.now().isoformat(),
            })

    print(f"  ✅ Hermes: {len(assets)} 个技能")
    return assets


# ── 2. Claude 技能收集 ────────────────────────────────

def collect_claude_skills():
    """扫描 Claude Code 的 skills 目录"""
    skills_dir = HOME / ".claude" / "skills"
    if not skills_dir.exists():
        print("  ⚠️ Claude skills 目录不存在")
        return []

    assets = []
    for item in sorted(skills_dir.iterdir()):
        if not item.is_dir():
            continue

        skill_md = item / "SKILL.md"
        summary = ""
        if skill_md.exists():
            content = read_text(skill_md, 30).strip()
            lines = content.split("\n")
            in_para = False
            para_lines = []
            for line in lines:
                s = line.strip()
                if s.startswith("#"):
                    if in_para:
                        break
                    continue
                if s.startswith("---") or s.startswith("```"):
                    continue
                if s:
                    in_para = True
                    para_lines.append(s)
                elif in_para:
                    break
            summary = " ".join(para_lines)[:200] if para_lines else ""

        assets.append({
            "type": "skill", "name": item.name, "path": str(item),
            "belongs_to": "claude", "project": f"claude-skills/{item.name}",
            "summary": summary or f"Claude Code 技能: {item.name}",
            "category": "Claude Skills", "status": "active",
            "tags": ["claude", "agent-skill"], "source_agent": "claude",
            "_collected": datetime.now().isoformat(),
        })

    print(f"  ✅ Claude: {len(assets)} 个技能")
    return assets


# ── 3. Reasonix 技能收集 ──────────────────────────────

def collect_reasonix_skills():
    """扫描 Reasonix 的 skills 目录"""
    skills_dir = HOME / ".reasonix" / "skills"
    if not skills_dir.exists():
        print("  ⚠️ Reasonix skills 目录不存在")
        return []

    assets = []
    for item in sorted(skills_dir.iterdir()):
        if item.is_file() and item.suffix == ".md":
            content = read_text(item, 15).strip()
            summary = ""
            for line in content.split("\n"):
                line = line.strip()
                if line and not line.startswith("#") and not line.startswith("---"):
                    summary = line[:200]
                    break
            assets.append({
                "type": "skill", "name": item.stem, "path": str(item),
                "belongs_to": "reasonix", "project": f"reasonix-skills/{item.stem}",
                "summary": summary or f"Reasonix 技能: {item.stem}",
                "category": "Reasonix Skills", "status": "active",
                "tags": ["reasonix", "agent-skill"], "source_agent": "reasonix",
                "_collected": datetime.now().isoformat(),
            })
        elif item.is_dir():
            skill_md = item / "SKILL.md"
            summary = ""
            if skill_md.exists():
                content = read_text(skill_md, 10).strip()
                for line in content.split("\n"):
                    line = line.strip()
                    if line and not line.startswith("#") and not line.startswith("---"):
                        summary = line[:200]
                        break
            assets.append({
                "type": "skill", "name": item.name, "path": str(item),
                "belongs_to": "reasonix", "project": f"reasonix-skills/{item.name}",
                "summary": summary or f"Reasonix 技能: {item.name}",
                "category": "Reasonix Skills", "status": "active",
                "tags": ["reasonix", "agent-skill"], "source_agent": "reasonix",
                "_collected": datetime.now().isoformat(),
            })

    print(f"  ✅ Reasonix: {len(assets)} 个技能")
    return assets


# ── 4. Composio 工具收集 ──────────────────────────────

# 已知工具包（来自 Reasonix 记忆 + Composio 文档）
COMPOSIO_TOOLKITS = {
    # 搜索
    "tavily": {"desc": "AI 搜索引擎", "cat": "搜索", "auth": False, "n": 5},
    "firecrawl": {"desc": "网页爬取与内容提取", "cat": "搜索", "auth": False, "n": 8},
    "perplexityai": {"desc": "AI 搜索问答", "cat": "搜索", "auth": False, "n": 3},
    "serpapi": {"desc": "搜索引擎结果 API", "cat": "搜索", "auth": False, "n": 10},
    "exa": {"desc": "语义搜索 API", "cat": "搜索", "auth": False, "n": 5},
    # 代码 & 开发
    "github": {"desc": "GitHub 仓库/PR/Issue 管理", "cat": "开发", "auth": True, "n": 85},
    "gitlab": {"desc": "GitLab 项目管理", "cat": "开发", "auth": True, "n": 60},
    "docker": {"desc": "容器管理", "cat": "开发", "auth": True, "n": 30},
    "codeinterpreter": {"desc": "代码沙箱执行", "cat": "开发", "auth": False, "n": 5},
    # 浏览器 & 多媒体
    "browserbase": {"desc": "无头浏览器自动化", "cat": "浏览器", "auth": False, "n": 10},
    "imagetotext": {"desc": "图片 OCR 文字提取", "cat": "多媒体", "auth": False, "n": 3},
    "texttoimage": {"desc": "AI 图片生成", "cat": "多媒体", "auth": False, "n": 5},
    "texttospeech": {"desc": "文字转语音", "cat": "多媒体", "auth": False, "n": 3},
    # 文档
    "pdfgenerator": {"desc": "PDF 文档生成", "cat": "文档", "auth": False, "n": 5},
    "rss": {"desc": "RSS 订阅解析", "cat": "文档", "auth": False, "n": 3},
    # 工具类
    "weather": {"desc": "天气查询", "cat": "工具", "auth": False, "n": 3},
    "ipapi": {"desc": "IP 地理位置", "cat": "工具", "auth": False, "n": 2},
    "currencyapi": {"desc": "汇率转换", "cat": "工具", "auth": False, "n": 3},
    # 通讯
    "gmail": {"desc": "Gmail 邮件管理", "cat": "通讯", "auth": True, "n": 25},
    "telegram": {"desc": "Telegram 消息/机器人", "cat": "通讯", "auth": True, "n": 20},
    "slack": {"desc": "Slack 工作区消息", "cat": "通讯", "auth": True, "n": 25},
    "twilio": {"desc": "短信/语音通话", "cat": "通讯", "auth": True, "n": 15},
    "sendgrid": {"desc": "SendGrid 邮件发送", "cat": "通讯", "auth": True, "n": 10},
    # 项目管理
    "notion": {"desc": "Notion 页面/数据库", "cat": "项目管理", "auth": True, "n": 30},
    "jira": {"desc": "Jira Issue/项目管理", "cat": "项目管理", "auth": True, "n": 40},
    "linear": {"desc": "Linear Issue 跟踪", "cat": "项目管理", "auth": True, "n": 20},
    "asana": {"desc": "Asana 任务管理", "cat": "项目管理", "auth": True, "n": 25},
    "trello": {"desc": "Trello 看板管理", "cat": "项目管理", "auth": True, "n": 20},
    "hubspot": {"desc": "HubSpot CRM", "cat": "项目管理", "auth": True, "n": 25},
    "salesforce": {"desc": "Salesforce CRM", "cat": "项目管理", "auth": True, "n": 30},
    # 办公
    "googledocs": {"desc": "Google Docs 文档协作", "cat": "办公", "auth": True, "n": 15},
    "googlesheets": {"desc": "Google Sheets 表格", "cat": "办公", "auth": True, "n": 20},
    "airtable": {"desc": "Airtable 数据库表格", "cat": "办公", "auth": True, "n": 15},
    # 设计
    "figma": {"desc": "Figma 设计文件操作", "cat": "设计", "auth": True, "n": 15},
    "canva": {"desc": "Canva 设计生成", "cat": "设计", "auth": True, "n": 10},
    # 电商 & 支付
    "stripe": {"desc": "Stripe 支付处理", "cat": "电商", "auth": True, "n": 30},
    "shopify": {"desc": "Shopify 店铺管理", "cat": "电商", "auth": True, "n": 35},
    # 云服务
    "aws": {"desc": "AWS 云服务", "cat": "云服务", "auth": True, "n": 120},
    "cloudflare": {"desc": "Cloudflare CDN/Workers", "cat": "云服务", "auth": True, "n": 25},
    "vercel": {"desc": "Vercel 部署", "cat": "云服务", "auth": True, "n": 15},
    "heroku": {"desc": "Heroku 应用部署", "cat": "云服务", "auth": True, "n": 15},
    # 数据库
    "postgres": {"desc": "PostgreSQL 数据库", "cat": "数据库", "auth": True, "n": 20},
    "mysql": {"desc": "MySQL 数据库", "cat": "数据库", "auth": True, "n": 15},
    "mongodb": {"desc": "MongoDB 文档数据库", "cat": "数据库", "auth": True, "n": 15},
    "redis": {"desc": "Redis 缓存", "cat": "数据库", "auth": True, "n": 10},
    "supabase": {"desc": "Supabase 后端服务", "cat": "数据库", "auth": True, "n": 15},
    "snowflake": {"desc": "Snowflake 数据仓库", "cat": "数据库", "auth": True, "n": 15},
    # AI 服务
    "openai": {"desc": "OpenAI API 调用", "cat": "AI", "auth": True, "n": 15},
    "anthropic": {"desc": "Anthropic Claude API", "cat": "AI", "auth": True, "n": 10},
    "huggingface": {"desc": "HuggingFace 模型推理", "cat": "AI", "auth": True, "n": 20},
    # 社交
    "twitter": {"desc": "Twitter/X 发推/搜索", "cat": "社交", "auth": True, "n": 20},
    "linkedin": {"desc": "LinkedIn 职业社交", "cat": "社交", "auth": True, "n": 15},
    "reddit": {"desc": "Reddit 帖子/评论", "cat": "社交", "auth": True, "n": 10},
    # 自动化
    "zapier": {"desc": "Zapier 自动化工作流", "cat": "自动化", "auth": True, "n": 15},
    "make": {"desc": "Make (Integromat) 自动化", "cat": "自动化", "auth": True, "n": 10},
    # 其他
    "calendly": {"desc": "Calendly 日程安排", "cat": "工具", "auth": True, "n": 8},
}


def collect_composio_tools():
    """从 Composio MCP 获取工具列表，或用已知工具包信息生成条目"""
    if not COMPOSIO_MCP.exists():
        print("  ⚠️ composio-mcp.json 不存在")
        return []

    mcp_config = read_json(COMPOSIO_MCP)
    mcp_url = mcp_config.get("url", "")
    tools_count = mcp_config.get("tools_count", 0)

    assets = []

    # 先尝试 HTTP 获取实际工具列表
    try:
        tools = fetch_composio_tools_http(mcp_url)
        if tools:
            for tool in tools:
                name = tool.get("name", "unknown")
                desc = tool.get("description", "")
                app = name.split("_")[0].lower() if "_" in name else "composio"
                assets.append({
                    "type": "tool", "name": name, "path": mcp_url,
                    "belongs_to": "composio", "project": f"composio/{app}",
                    "summary": desc[:200] if desc else f"Composio 工具: {name}",
                    "category": f"Composio/{app}", "status": "active",
                    "tags": ["composio", app, "mcp-tool"], "source_agent": "composio",
                    "_collected": datetime.now().isoformat(),
                })
            print(f"  ✅ Composio: {len(assets)} 个工具 (HTTP 实时获取)")
            return assets
    except Exception as e:
        print(f"  ⚠️ Composio HTTP 获取失败: {e}")
        print(f"     使用已知工具包信息 ({len(COMPOSIO_TOOLKITS)} 个 toolkit)")

    # 用已知工具包信息生成条目
    for toolkit_name, info in COMPOSIO_TOOLKITS.items():
        auth_tag = "需授权" if info["auth"] else "免授权"
        assets.append({
            "type": "tool", "name": toolkit_name, "path": mcp_url,
            "belongs_to": "composio", "project": f"composio/{toolkit_name}",
            "summary": f"{info['desc']} — ~{info['n']} 个工具 ({auth_tag})",
            "category": f"Composio/{info['cat']}", "status": "active",
            "tags": ["composio", toolkit_name, info["cat"].lower(), "mcp-tool"],
            "source_agent": "composio", "tools_estimate": info["n"],
            "needs_auth": info["auth"], "_collected": datetime.now().isoformat(),
        })

    print(f"  ✅ Composio: {len(assets)} 个工具包 (~{tools_count} 个工具)")
    return assets


def fetch_composio_tools_http(mcp_url):
    """通过 MCP Streamable HTTP 协议获取工具列表（带重定向处理）"""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }

    actual_url = mcp_url
    for attempt in range(3):
        init_payload = json.dumps({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26", "capabilities": {},
                "clientInfo": {"name": "skill-collector", "version": "1.0.0"}
            }
        }).encode("utf-8")

        req = urllib.request.Request(actual_url, data=init_payload, headers=headers, method="POST")
        try:
            resp = urllib.request.urlopen(req, timeout=30, context=ctx)
            break
        except urllib.error.HTTPError as e:
            if e.code == 307:
                loc = e.headers.get("Location", "")
                if loc.startswith("/"):
                    from urllib.parse import urlparse
                    parsed = urlparse(actual_url)
                    actual_url = f"{parsed.scheme}://{parsed.netloc}{loc}"
                else:
                    actual_url = loc
                continue
            raise
    else:
        return None

    session_id = resp.headers.get("Mcp-Session-Id", "")
    resp_data = resp.read().decode("utf-8")

    result = None
    try:
        obj = json.loads(resp_data)
        result = obj.get("result", obj)
    except json.JSONDecodeError:
        for line in resp_data.split("\n"):
            if line.strip().startswith("data: "):
                try:
                    obj = json.loads(line.strip()[6:])
                    result = obj.get("result", obj)
                    break
                except json.JSONDecodeError:
                    continue

    if not result:
        return None

    # tools/list
    list_payload = json.dumps({
        "jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}
    }).encode("utf-8")

    headers2 = dict(headers)
    if session_id:
        headers2["Mcp-Session-Id"] = session_id

    req2 = urllib.request.Request(actual_url, data=list_payload, headers=headers2, method="POST")
    resp2 = urllib.request.urlopen(req2, timeout=60, context=ctx)
    resp2_data = resp2.read().decode("utf-8")

    result2 = None
    try:
        obj2 = json.loads(resp2_data)
        result2 = obj2.get("result", obj2)
    except json.JSONDecodeError:
        for line in resp2_data.split("\n"):
            if line.strip().startswith("data: "):
                try:
                    obj2 = json.loads(line.strip()[6:])
                    result2 = obj2.get("result", obj2)
                    break
                except json.JSONDecodeError:
                    continue

    if result2 and "tools" in result2:
        return result2["tools"]
    return None


# ── 5. 合并写入 ───────────────────────────────────────

def merge_and_write(all_skills):
    """合并新技能到现有 assets.json，去重"""
    existing = []
    if ASSETS_FILE.exists():
        existing = read_json(ASSETS_FILE)

    seen = set()
    for a in existing:
        key = (a.get("source_agent", ""), a.get("name", ""))
        if key[0]:
            seen.add(key)

    merged = list(existing)
    added = 0
    for skill in all_skills:
        key = (skill.get("source_agent", ""), skill.get("name", ""))
        if key not in seen:
            merged.append(skill)
            seen.add(key)
            added += 1

    with open(ASSETS_FILE, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)

    csv_file = CATALOG_DIR / "assets.csv"
    write_csv(merged, csv_file)

    return len(existing), added, len(merged)


def write_csv(assets, path):
    """写 CSV 版本"""
    import csv
    fields = ["type", "name", "path", "belongs_to", "project", "summary",
              "status", "category", "source_agent", "tags"]
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for a in assets:
            row = dict(a)
            if isinstance(row.get("tags"), list):
                row["tags"] = ";".join(row["tags"])
            writer.writerow(row)


# ── 主函数 ────────────────────────────────────────────

def main():
    print("🔍 全智能体技能收集器启动")
    print(f"   时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()

    all_skills = []

    print("📡 [1/4] 扫描 Hermes 技能...")
    all_skills.extend(collect_hermes_skills())

    print("📡 [2/4] 扫描 Claude 技能...")
    all_skills.extend(collect_claude_skills())

    print("📡 [3/4] 扫描 Reasonix 技能...")
    all_skills.extend(collect_reasonix_skills())

    print("📡 [4/4] 获取 Composio 工具...")
    all_skills.extend(collect_composio_tools())

    print("\n📦 合并到 assets.json...")
    old_count, added, new_count = merge_and_write(all_skills)

    print(f"\n{'='*50}")
    print(f"📊 收集完成!")
    print(f"   原有资产: {old_count}")
    print(f"   新增技能: {added}")
    print(f"   总计资产: {new_count}")
    print(f"{'='*50}")

    cats = {}
    for a in all_skills:
        cat = a.get("category", "其他")
        cats[cat] = cats.get(cat, 0) + 1
    print("\n📋 分类统计:")
    for cat, count in sorted(cats.items(), key=lambda x: -x[1]):
        print(f"   {cat}: {count}")


if __name__ == "__main__":
    main()
