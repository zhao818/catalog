#!/usr/bin/env python3
"""
资产目录扫描器 — 元数据提取引擎

优先级链:
  asset.json 存在 → 直接解析
  ↓ 不存在
  结构化提取 (README.md / package.json / SKILL.md / docstring)
  ↓ 字段不完整
  LLM fallback (gpt-4o-mini) 补全剩余字段

输出: assets.json + assets.csv
"""

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Optional

import yaml

# ── 常量 ──────────────────────────────────────────────

SCHEMA_FIELDS = [
    "type", "name", "path",
    "belongs_to", "project",
    "summary", "description", "purpose", "use_case",
    "status", "status_detail", "deprecated_reason", "superseded_by",
    "entry_file", "language", "dependencies", "how_to_run",
    "inputs", "outputs",
    "pipeline_stage",
    "tags",
    "created", "last_modified", "last_verified",
    "known_issues",
]

DEFAULT_STATUS = "wip"
DEFAULT_PIPELINE = "utility"

# ── 工具函数 ──────────────────────────────────────────

def load_config(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def file_hash(path: str) -> str:
    """SHA256 前 12 位，用于变更检测"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()[:12]


def read_head(path: str, n: int = 100) -> str:
    """读取文件前 N 行"""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = []
            for i, line in enumerate(f):
                if i >= n:
                    break
                lines.append(line)
            return "".join(lines)
    except Exception:
        return ""


def mtime_iso(path: str) -> str:
    """文件的 ISO 格式修改时间"""
    try:
        return time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(path)))
    except Exception:
        return ""


def should_skip(name: str, patterns: list[str]) -> bool:
    """检查文件/目录名是否匹配跳过模式"""
    for pat in patterns:
        if pat.startswith("*."):
            if name.endswith(pat[1:]):
                return True
        elif pat == name:
            return True
    return False


# ── 结构化提取器 ──────────────────────────────────────

def extract_from_asset_json(dir_path: str) -> Optional[dict]:
    """读取 asset.json，存在则原样返回"""
    p = os.path.join(dir_path, "asset.json")
    if os.path.isfile(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            data["_source"] = "asset.json"
            return data
        except Exception:
            pass
    return None


def extract_from_readme(dir_path: str) -> dict:
    """从 README.md 提取项目名和描述"""
    for name in ("README.md", "readme.md", "Readme.md"):
        p = os.path.join(dir_path, name)
        if os.path.isfile(p):
            text = read_head(p, 60)
            # 提取第一个 # 标题作为 name
            title_match = re.search(r"^#\s+(.+)", text, re.MULTILINE)
            project_name = title_match.group(1).strip() if title_match else None
            # 提取标题后的第一段非空文字作为 summary
            lines = text.split("\n")
            summary = None
            in_paragraph = False
            para_lines = []
            for line in lines:
                stripped = line.strip()
                if stripped.startswith("#") or stripped.startswith("```") or stripped.startswith("!["):
                    if in_paragraph:
                        break
                    continue
                if stripped:
                    in_paragraph = True
                    para_lines.append(stripped)
                elif in_paragraph:
                    break
            if para_lines:
                summary = " ".join(para_lines)[:200]
            return {
                "name": project_name,
                "summary": summary,
                "_source": "README.md",
            }
    return {"_source": "none"}


def extract_from_package_json(dir_path: str) -> dict:
    """从 package.json 提取元数据"""
    p = os.path.join(dir_path, "package.json")
    if not os.path.isfile(p):
        return {}
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return {}
    deps = {}
    deps.update(data.get("dependencies", {}))
    deps.update(data.get("devDependencies", {}))
    scripts = data.get("scripts", {})
    how_to_run = None
    if "start" in scripts:
        how_to_run = f"npm start  # {scripts['start']}"
    elif "dev" in scripts:
        how_to_run = f"npm run dev  # {scripts['dev']}"
    return {
        "name": data.get("name"),
        "summary": data.get("description"),
        "language": "javascript/typescript",
        "dependencies": list(deps.keys())[:20] if deps else None,
        "how_to_run": how_to_run,
        "entry_file": data.get("main"),
        "_source": "package.json",
    }


def extract_python_metadata(file_path: str) -> dict:
    """从 Python 文件的 docstring 和 import 提取元数据"""
    text = read_head(file_path, 80)
    if not text.strip():
        return {}
    # docstring
    doc_match = re.search(r'^\s*("""|\'\'\')\s*\n?(.*?)\1', text, re.DOTALL)
    doc = doc_match.group(2).strip() if doc_match else None
    # imports
    imports = re.findall(r"^\s*(?:import|from)\s+(\S+)", text, re.MULTILINE)
    # argparse
    has_argparse = "argparse" in text
    return {
        "summary": doc[:200] if doc else None,
        "description": doc if doc else None,
        "language": "python",
        "dependencies": list(set(imports))[:15] if imports else None,
        "_source": "docstring",
    }


def extract_from_skill_md(dir_path: str) -> dict:
    """从 SKILL.md 提取技能元数据"""
    p = os.path.join(dir_path, "SKILL.md")
    if not os.path.isfile(p):
        return {}
    text = read_head(p, 80)
    meta = {"_source": "SKILL.md"}
    # YAML frontmatter
    fm_match = re.search(r"^---\s*\n(.*?)\n---", text, re.DOTALL)
    if fm_match:
        try:
            fm = yaml.safe_load(fm_match.group(1))
            if isinstance(fm, dict):
                meta["name"] = fm.get("name") or fm.get("title")
                meta["summary"] = fm.get("description")
                meta["tags"] = fm.get("tags")
        except Exception:
            pass
    # 第一个 # 标题 fallback
    if not meta.get("name"):
        title_match = re.search(r"^#\s+(.+)", text, re.MULTILINE)
        if title_match:
            meta["name"] = title_match.group(1).strip()
    return meta


def extract_structured(dir_path: str, config: dict) -> dict:
    """串联所有结构化提取器，返回部分填充的元数据 dict"""
    meta = {}

    # 1. README
    readme_meta = extract_from_readme(dir_path)
    meta.update({k: v for k, v in readme_meta.items() if v and not k.startswith("_")})
    source = readme_meta.get("_source", "none")

    # 2. package.json
    pkg_meta = extract_from_package_json(dir_path)
    if pkg_meta.get("name"):
        meta.update({k: v for k, v in pkg_meta.items() if v and not k.startswith("_")})
        source = "package.json"

    # 3. SKILL.md
    skill_meta = extract_from_skill_md(dir_path)
    if skill_meta.get("name") or skill_meta.get("summary"):
        meta.update({k: v for k, v in skill_meta.items() if v and not k.startswith("_")})
        source = "SKILL.md"

    # 4. Python files — 扫描目录下所有 .py 文件找入口
    py_files = sorted(Path(dir_path).rglob("*.py"))
    if py_files:
        # 优先找包含 if __name__ == "__main__" 的文件作为入口
        entry = None
        for pf in py_files:
            head = read_head(str(pf), 80)
            if 'if __name__' in head:
                entry = str(pf.relative_to(dir_path))
                py_meta = extract_python_metadata(str(pf))
                meta.update({k: v for k, v in py_meta.items() if v and not k.startswith("_")})
                break
        if not entry and py_files:
            # fallback: 最大的 .py 文件
            entry = str(max(py_files, key=lambda p: p.stat().st_size).relative_to(dir_path))
            py_meta = extract_python_metadata(str(max(py_files, key=lambda p: p.stat().st_size)))
            meta.update({k: v for k, v in py_meta.items() if v and not k.startswith("_")})
        if entry:
            meta["entry_file"] = entry
            if source == "none":
                source = "docstring"

    meta["_structured_source"] = source
    return meta


# ── LLM 补全 ──────────────────────────────────────────

LLM_PROMPT = """你是一个代码资产档案员。请分析以下文件/项目，输出 JSON 格式的元数据。

## 文件路径
{file_path}

## 文件内容（前 N 行）
```
{content}
```

## 已知的结构化信息（可能不完整）
```json
{partial}
```

## 输出要求
请输出完整的 JSON 对象，补充所有缺失字段。字段说明：

- type: "project" | "skill" | "script"（必填）
- name: 资产名称（必填）
- path: 相对于扫描根目录的路径
- belongs_to: 父项目名（独立项目填自身）
- project: 最终归属的项目名（脚本和技能必填）
- summary: 一句话简述（≤80字，必填）
- description: 详细功能说明（2-5句话，必填）
- purpose: 设计目的，解决什么问题
- use_case: 典型使用场景
- status: "active" | "wip" | "deprecated" | "archived" | "broken"（必填）
- status_detail: 状态补充说明
- deprecated_reason: 废弃原因（仅 status=deprecated 时）
- superseded_by: 被什么替代（仅 status=deprecated 时）
- entry_file: 入口文件名（相对路径）
- language: 编程语言（python/javascript/typescript/go/rust/shell/...）
- dependencies: 关键依赖列表
- how_to_run: 如何运行（命令行示例）
- inputs: 输入描述
- outputs: 输出描述
- pipeline_stage: "dev" | "test" | "build" | "deploy" | "content-production" | "automation" | "utility"（必填）
- tags: 标签数组，3-6个
- known_issues: 已知问题数组（从TODO/FIXME/HACK注释中提取）
- last_modified: ISO 日期

只输出 JSON，不要任何额外文字。"""


def call_llm(file_path: str, content: str, partial: dict, config: dict) -> dict:
    """调用 LLM API 补全元数据"""
    llm_cfg = config.get("llm", {})
    provider = llm_cfg.get("provider", "openai")
    model = llm_cfg.get("model", "gpt-4o-mini")
    api_key = os.environ.get(llm_cfg.get("api_key_env", "OPENAI_API_KEY"), "")
    endpoint = llm_cfg.get("endpoint") or "https://api.openai.com/v1/chat/completions"
    max_tokens = llm_cfg.get("max_tokens", 800)
    temperature = llm_cfg.get("temperature", 0.1)

    prompt = LLM_PROMPT.format(
        file_path=file_path,
        content=content[:4000],  # 截断
        partial=json.dumps(partial, ensure_ascii=False, indent=2),
    )

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "你是一个精确的代码资产元数据提取器。只输出 JSON。"},
            {"role": "user", "content": prompt},
        ],
        "max_tokens": max_tokens,
        "temperature": temperature,
    }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    if not api_key:
        print(f"  [SKIP LLM] No API key set (env {llm_cfg.get('api_key_env', 'OPENAI_API_KEY')})", file=sys.stderr)
        return {}

    try:
        import urllib.request

        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        raw = body["choices"][0]["message"]["content"].strip()
        # 提取 JSON 块
        json_match = re.search(r"\{.*\}", raw, re.DOTALL)
        if json_match:
            result = json.loads(json_match.group(0))
            result["_source"] = "llm"
            return result
    except Exception as e:
        print(f"  [WARN] LLM call failed for {file_path}: {e}", file=sys.stderr)
    return {}


# ── 主扫描逻辑 ────────────────────────────────────────

def infer_type_from_path(path: str, config: dict) -> str:
    """从路径推断资产类型"""
    for group_key, sources in config.get("scan_sources", {}).items():
        for src in sources:
            src_path = os.path.normpath(src.get("path", ""))
            norm_path = os.path.normpath(path)
            if norm_path.startswith(src_path) or src_path in norm_path:
                return src.get("type", group_key.rstrip("s"))
    return "script"


def scan_project(dir_path: str, config: dict) -> Optional[dict]:
    """扫描一个项目目录 — 目录本身就是一个资产，不递归"""
    read_lines = config.get("scan", {}).get("read_head_lines", 100)
    return scan_single_asset(dir_path, "project", config, read_lines)


def scan_directory(dir_path: str, asset_type: str, config: dict) -> list[dict]:
    """扫描一个目录，返回资产列表（用于 skills / scripts）"""
    results = []
    skip_pats = config.get("scan", {}).get("skip_patterns", [])
    ignore_files = config.get("scan", {}).get("ignore_files", [])
    read_lines = config.get("scan", {}).get("read_head_lines", 100)

    if not os.path.isdir(dir_path):
        return results

    seen = set()

    # 先遍历子目录（每个子目录是一个资产）
    try:
        entries = sorted(os.listdir(dir_path))
    except PermissionError:
        return results

    for entry in entries:
        # 跳过隐藏目录和匹配跳过模式的文件
        if entry.startswith("."):
            continue
        if should_skip(entry, skip_pats):
            continue
        if entry in ignore_files:
            continue

        full_path = os.path.join(dir_path, entry)

        if os.path.isdir(full_path):
            # 子目录 = 一个资产
            meta = scan_single_asset(full_path, asset_type, config, read_lines)
            if meta:
                results.append(meta)
                seen.add(entry)
        elif os.path.isfile(full_path) and asset_type == "script":
            # 脚本目录的顶层文件 = 单个脚本资产
            if should_skip(entry, skip_pats):
                continue
            # 只扫描代码文件
            code_exts = (".py", ".js", ".ts", ".sh", ".ps1", ".go", ".rs", ".rb", ".lua")
            if entry.endswith(code_exts) or entry.endswith(".bat") or entry.endswith(".cmd"):
                meta = scan_single_asset(full_path, "script", config, read_lines)
                if meta:
                    results.append(meta)

    return results


def scan_single_asset(path: str, asset_type: str, config: dict, read_lines: int) -> Optional[dict]:
    """扫描单个资产（目录或文件）"""
    print(f"  Scanning: {path}")

    # Step 1: asset.json 优先
    if os.path.isdir(path):
        meta = extract_from_asset_json(path)
        if meta:
            meta.setdefault("type", asset_type)
            meta.setdefault("path", path)
            meta.setdefault("last_modified", mtime_iso(path))
            return sanitize_meta(meta)

    # Step 2: 结构化提取
    if os.path.isdir(path):
        meta = extract_structured(path, config)
    else:
        # 单文件
        meta = {}
        if path.endswith(".py"):
            meta = extract_python_metadata(path)
        if not meta.get("summary"):
            # 读文件头作为 content
            pass
        meta["entry_file"] = os.path.basename(path)

    meta.setdefault("type", asset_type)
    meta.setdefault("path", path)
    meta.setdefault("last_modified", mtime_iso(path))

    if os.path.isfile(path):
        meta.setdefault("name", os.path.splitext(os.path.basename(path))[0])
    else:
        # 目录：用目录名作为 name，优先于 docstring 提取的名称
        dir_name = os.path.basename(path)
        meta["name"] = dir_name  # 强制用目录名，防止被 docstring 覆盖
        meta.setdefault("name", dir_name)

    structured_source = meta.pop("_structured_source", "none")

    # Step 3: 判断是否需要 LLM 补全
    import re as _re
    required_fields = ["summary", "description", "purpose"]
    needs_llm = any(not meta.get(f) for f in required_fields)
    # 如果 description 太短或等于 summary，也需要 LLM 补全
    if not needs_llm:
        desc = meta.get("description", "")
        summary = meta.get("summary", "")
        if len(desc) < 50 or desc == summary:
            needs_llm = True
    # 如果 name/description/tags 全英文（无 CJK 字符），强制 LLM 补全中文
    if not needs_llm:
        text_to_check = " ".join([
            meta.get("name", ""),
            meta.get("description", ""),
            meta.get("summary", ""),
            " ".join(meta.get("tags", [])),
        ])
        has_cjk = bool(_re.search(r'[\u4e00-\u9fff]', text_to_check))
        if not has_cjk and meta.get("type") != "script":
            needs_llm = True

    if needs_llm:
        # 保存原始值，防止 LLM 覆盖
        original_entry = meta.get("entry_file")
        original_name = meta.get("name")
        # 准备 LLM 输入
        if os.path.isdir(path):
            # 读 README + 主要代码文件
            content_parts = []
            readme_path = os.path.join(path, "README.md")
            if os.path.isfile(readme_path):
                content_parts.append(f"=== README.md ===\n{read_head(readme_path, read_lines)}")
            # 找入口文件
            entry = meta.get("entry_file")
            if entry:
                entry_path = os.path.join(path, entry)
                if os.path.isfile(entry_path):
                    content_parts.append(f"=== {entry} ===\n{read_head(entry_path, read_lines)}")
            elif os.path.isdir(path):
                # 找任意 .py / .js / .ts 文件
                for ext in (".py", ".js", ".ts", ".go", ".rs"):
                    for f in Path(path).glob(f"*{ext}"):
                        content_parts.append(f"=== {f.name} ===\n{read_head(str(f), read_lines)}")
                        break
                    if content_parts:
                        break
            content = "\n\n".join(content_parts) if content_parts else f"Directory: {path}"
        else:
            content = read_head(path, read_lines)

        llm_meta = call_llm(path, content, meta, config)
        if llm_meta:
            # LLM 结果覆盖/补全字段
            for k, v in llm_meta.items():
                if v and not k.startswith("_"):
                    meta[k] = v
            meta["_source"] = "llm"
            # 强制保持关键字段，防止 LLM 误判
            meta["type"] = asset_type
            if asset_type == "project":
                # LLM 可能把 project 的 path/name 改成子文件路径，保护原始值
                meta["path"] = path
                meta["name"] = original_name or meta.get("name")
                meta["entry_file"] = original_entry or meta.get("entry_file")
        else:
            meta["_source"] = structured_source
    else:
        meta["_source"] = structured_source

    return sanitize_meta(meta)


def sanitize_meta(meta: dict) -> dict:
    """清理和规范化元数据"""
    # 移除内部字段
    meta.pop("_structured_source", None)
    meta.pop("_source", None)
    # 保证必需字段有默认值
    meta.setdefault("type", "script")
    meta.setdefault("status", DEFAULT_STATUS)
    meta.setdefault("pipeline_stage", DEFAULT_PIPELINE)
    meta.setdefault("tags", [])
    meta.setdefault("known_issues", [])
    meta.setdefault("dependencies", [])
    meta.setdefault("summary", meta.get("name", "Unknown"))
    meta.setdefault("description", meta.get("summary", ""))
    # 如果 belongs_to 没设置，默认等于自身或 project
    if not meta.get("belongs_to"):
        meta["belongs_to"] = meta.get("project") or meta.get("name", "")
    if not meta.get("project"):
        meta["project"] = meta.get("belongs_to") or meta.get("name", "")
    # 规范化 status
    valid_statuses = {"active", "wip", "deprecated", "archived", "broken"}
    if meta.get("status") not in valid_statuses:
        meta["status"] = DEFAULT_STATUS
    return meta


# ── 智能体扫描 ────────────────────────────────────────

def run_cmd(cmd: str, timeout: int = 10) -> Optional[str]:
    """运行命令并返回输出"""
    import subprocess
    try:
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return result.stdout.strip() if result.returncode == 0 else None
    except Exception:
        return None

def get_version(cmd: str) -> Optional[str]:
    """获取命令版本（只取第一行）"""
    output = run_cmd(f"{cmd} --version 2>/dev/null")
    if output:
        return output.split('\n')[0].strip()
    return None

def read_json_file(path: str) -> dict:
    """读取 JSON 文件"""
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        return {"_error": str(e)}

def scan_agent_config(agent_id: str, agent_def: dict) -> Optional[dict]:
    """扫描单个智能体的配置"""
    config_path_template = agent_def.get("config_path", "")
    if not config_path_template:
        return None
    
    # 展开 ~ 路径
    config_path = os.path.expanduser(config_path_template)
    if not os.path.exists(config_path):
        print(f"  [SKIP] Config not found: {config_path}")
        return None
    
    # 读取配置
    if config_path.endswith('.json'):
        config = read_json_file(config_path)
    elif config_path.endswith(('.yaml', '.yml')):
        with open(config_path, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f)
    else:
        config = {}
    
    # 获取版本
    cmd = agent_def.get("cmd", agent_id)
    version = get_version(cmd)
    
    # 提取模型信息
    model_extractor = agent_def.get("model_extractor", {})
    model_info = {}
    for key, path in model_extractor.items():
        parts = path.split('.')
        value = config
        for part in parts:
            if isinstance(value, dict):
                value = value.get(part)
            else:
                value = None
                break
        if value:
            model_info[key] = value
    
    # 构建资产元数据
    meta = {
        "type": "agent",
        "kind": "agent",
        "name": agent_def.get("name", agent_id),
        "path": config_path,
        "summary": f"{agent_def.get('name', agent_id)} — {version or 'v?.?.?'}",
        "description": agent_def.get("description", ""),
        "status": "active" if version else "not_installed",
        "entry_file": os.path.basename(config_path),
        "last_modified": mtime_iso(config_path),
        "tags": agent_def.get("tags", []),
        "agent": {
            "id": agent_id,
            "version": version,
            "cmd": cmd,
            "config_path": config_path,
            "model": model_info,
            "raw_config": config
        }
    }
    
    return meta

def scan_all_agents(config: dict) -> list[dict]:
    """扫描所有智能体配置"""
    agents_config = config.get("agents", {})
    if not agents_config:
        return []
    
    results = []
    for agent_id, agent_def in agents_config.items():
        print(f"  📡 Scanning agent: {agent_id}")
        meta = scan_agent_config(agent_id, agent_def)
        if meta:
            results.append(meta)
            print(f"    ✅ {meta['name']}: {meta['summary']}")
        else:
            print(f"    ❌ {agent_id}: config not found")
    
    return results


# ── 入口 ──────────────────────────────────────────────

def scan_all(config: dict, dry_run: bool = False) -> list[dict]:
    """执行全量扫描"""
    all_assets = []
    sources = config.get("scan_sources", {})
    config_dir = os.path.dirname(os.path.abspath(config.get("_config_path", "catalog/config.yaml")))

    for group_key, source_list in sources.items():
        if group_key not in ("projects", "skills", "scripts"):
            continue
        for src in source_list:
            path = src.get("path", "")
            asset_type = src.get("type", group_key.rstrip("s"))
            # 解析相对路径
            if not os.path.isabs(path):
                path = os.path.normpath(os.path.join(config_dir, path))
            if not os.path.exists(path):
                print(f"  [SKIP] Path not found: {path}")
                continue
            print(f"\n📁 Scanning {group_key}: {path}")
            if dry_run:
                print(f"  [DRY RUN] would scan {path}")
                continue

            # 区分扫描策略
            if asset_type == "project":
                # 项目：目录本身就是一个资产
                meta = scan_project(path, config)
                if meta:
                    all_assets.append(meta)
                    print(f"  → 1 project")
            else:
                # 技能 / 脚本：子目录/文件各是一个资产
                assets = scan_directory(path, asset_type, config)
                all_assets.extend(assets)
                print(f"  → {len(assets)} assets found")

    # 扫描智能体配置
    if not dry_run:
        print(f"\n🤖 Scanning agents...")
        agents = scan_all_agents(config)
        all_assets.extend(agents)
        print(f"  → {len(agents)} agents found")

    return all_assets


def save_output(assets: list[dict], json_path: str, csv_path: Optional[str] = None):
    """保存 assets.json 和可选的 assets.csv"""
    # JSON
    os.makedirs(os.path.dirname(json_path) or ".", exist_ok=True)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(assets, f, ensure_ascii=False, indent=2)
    print(f"\n✅ Saved {len(assets)} assets → {json_path}")

    # CSV
    if csv_path:
        flat_fields = [
            "type", "name", "path", "belongs_to", "project",
            "summary", "status", "status_detail",
            "entry_file", "language", "how_to_run",
            "pipeline_stage", "last_modified", "last_verified",
        ]
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=flat_fields, extrasaction="ignore")
            writer.writeheader()
            for asset in assets:
                row = {k: asset.get(k, "") for k in flat_fields}
                # 列表字段转字符串
                row["tags"] = ", ".join(asset.get("tags", []))
                writer.writerow(row)
        print(f"✅ CSV saved → {csv_path}")


def main():
    parser = argparse.ArgumentParser(description="资产目录扫描器")
    parser.add_argument("--config", default="catalog/config.yaml", help="配置文件路径")
    parser.add_argument("--scan", action="store_true", help="执行全量扫描")
    parser.add_argument("--dry-run", action="store_true", help="只列出扫描源，不实际扫描")
    parser.add_argument("--output", "-o", default="catalog/assets.json", help="JSON 输出路径")
    parser.add_argument("--csv", default="catalog/assets.csv", help="CSV 输出路径")
    parser.add_argument("--path", help="只扫描单个路径（用于 watchdog 增量更新）")
    parser.add_argument("--asset-type", default="script", help="单路径扫描时的资产类型")
    args = parser.parse_args()

    # 加载配置
    if not os.path.isfile(args.config):
        print(f"Config not found: {args.config}")
        sys.exit(1)
    config = load_config(args.config)
    config["_config_path"] = os.path.abspath(args.config)

    if args.dry_run:
        scan_all(config, dry_run=True)
        return

    if args.path:
        # 单文件增量扫描
        read_lines = config.get("scan", {}).get("read_head_lines", 100)
        meta = scan_single_asset(args.path, args.asset_type, config, read_lines)
        if meta:
            print(json.dumps(meta, ensure_ascii=False, indent=2))
    elif args.scan:
        # 全量扫描
        assets = scan_all(config)
        save_output(assets, args.output, args.csv)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
