#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
季度审计：全仓库结构审查、归档规则执行、能力目录同步
运行：python catalog/scripts/audit_quarterly.py
"""
import os
import re
import json
from pathlib import Path
from datetime import datetime

MEMORY_ROOT = Path(os.environ.get("MEMORY_ROOT", Path.home() / "claude-memory"))

def audit_structure():
    """审查目录结构是否符合 FILING-RULES.md 决策树"""
    print("🏗️ 审查目录结构...")
    expected_dirs = {
        "global/tools": "工具用法",
        "global/workflows": "工作流模板",
        "global/feedback": "用户反馈/教训",
        "pitfalls": "踩坑记录",
        "people": "用户偏好/画像",
        "projects": "项目经验",
        "skills": "技能定义",
        "articles": "已发布文章",
    }
    
    missing = []
    for d, desc in expected_dirs.items():
        if not (MEMORY_ROOT / d).exists():
            missing.append((d, desc))
    
    if missing:
        print("  ⚠️ 缺少目录:")
        for d, desc in missing:
            print(f"    {d}/ ({desc})")
    else:
        print("  ✅ 核心目录齐全")
    return missing

def audit_filing_rules_compliance():
    """检查新增文件是否走决策树（抽样）"""
    print("📋 检查归档规则合规性...")
    # 最近 90 天新增/修改的 .md
    import subprocess
    ok, out, _ = run(f'git log --since="90 days ago" --name-only --pretty=format: -- "*.md"')
    if not ok:
        print("  ⚠️ Git 日志获取失败")
        return []
    
    recent_files = set(line.strip() for line in out.splitlines() if line.strip().endswith(".md"))
    print(f"  近 90 天变动文件: {len(recent_files)} 个")
    
    # 抽样检查前 10 个
    non_compliant = []
    for f in list(recent_files)[:10]:
        path = Path(f)
        if not path.exists():
            continue
        content = path.read_text(encoding="utf-8", errors="ignore")
        # 必须有 front matter
        if not content.startswith("---"):
            non_compliant.append(f"{path}: 缺少 front matter")
        # 必须有 name/description/metadata
        if "name:" not in content or "description:" not in content:
            non_compliant.append(f"{path}: 缺少 name/description")
    
    if non_compliant:
        print("  ⚠️ 疑似不合规:")
        for n in non_compliant:
            print(f"    {n}")
    else:
        print("  ✅ 抽样合规")
    return non_compliant

def sync_capabilities():
    """同步 CAPABILITIES.md（从 global/tools/ 提取）"""
    print("🔄 同步能力目录...")
    tools_dir = MEMORY_ROOT / "global/tools"
    if not tools_dir.exists():
        print("  ⚠️ global/tools 不存在")
        return False
    
    tools = []
    for md in tools_dir.glob("*.md"):
        if md.name in ("README.md", "CAPABILITIES.md"):
            continue
        content = md.read_text(encoding="utf-8", errors="ignore")
        # 提取 name/description
        name_match = re.search(r'^name:\s*(.+)$', content, re.MULTILINE)
        desc_match = re.search(r'^description:\s*(.+)$', content, re.MULTILINE)
        name = name_match.group(1).strip() if name_match else md.stem
        desc = desc_match.group(1).strip() if desc_match else ""
        tools.append({"file": md.name, "name": name, "desc": desc[:80]})
    
    print(f"  发现 {len(tools)} 个工具文档")
    # 这里可以更新 CAPABILITIES.md，简化版只打印
    for t in tools:
        print(f"    - {t['name']}: {t['desc']}")
    return True

def audit_triggers_coverage():
    """检查 TRIGGERS.md 关键词覆盖率"""
    print("🎯 检查触发词覆盖...")
    triggers = MEMORY_ROOT / "TRIGGERS.md"
    memory = MEMORY_ROOT / "MEMORY.md"
    if not triggers.exists() or not memory.exists():
        return []
    
    trig_content = triggers.read_text(encoding="utf-8")
    mem_content = memory.read_text(encoding="utf-8")
    
    # 提取 MEMORY.md 所有文件路径
    file_paths = re.findall(r'\]\(([^)]+\.md)\)', mem_content)
    local_files = [p for p in file_paths if not p.startswith("http")]
    
    missing_triggers = []
    for f in local_files:
        # 简单检查：文件名关键词是否在 TRIGGERS.md
        keywords = Path(f).stem.replace('-', ' ').split()
        if not any(kw.lower() in trig_content.lower() for kw in keywords if len(kw) > 3):
            missing_triggers.append(f)
    
    if missing_triggers:
        print(f"  ⚠️ {len(missing_triggers)} 个文件可能缺触发词:")
        for f in missing_triggers[:10]:
            print(f"    {f}")
    else:
        print("  ✅ 触发词覆盖良好")
    return missing_triggers

def update_filing_rules():
    """更新季度审计时间戳"""
    filing = MEMORY_ROOT / "FILING-RULES.md"
    if not filing.exists():
        return
    content = filing.read_text(encoding="utf-8")
    today = datetime.now().strftime("%Y-%m-%d")
    content = re.sub(
        r"上次季度审计:\s*\d{4}-\d{2}-\d{2}",
        f"上次季度审计: {today}",
        content
    )
    filing.write_text(content, encoding="utf-8")
    print(f"  ✅ 更新季度审计时间: {today}")

def run_git_audit():
    """运行 git 审计（提交频率、作者、大文件）"""
    print("📊 Git 统计审计...")
    ok, out, _ = run('git log --since="90 days ago" --pretty=format:"%an|%ad|%s" --date=short')
    if not ok:
        return
    
    commits = out.strip().split('\n')
    authors = {}
    for c in commits:
        if '|' in c:
            author = c.split('|')[0]
            authors[author] = authors.get(author, 0) + 1
    
    print(f"  近 90 天提交: {len(commits)} 次")
    for a, n in sorted(authors.items(), key=lambda x: -x[1]):
        print(f"    {a}: {n} 次")
    
    # 大文件历史
    ok, out, _ = run('git log --all --full-history -- "*.md" | grep -E "^(commit|Author|Date)" | head -20')
    # 简化：只提示

def main():
    print(f"🏛️ 季度审计 - {datetime.now().strftime('%Y-%m-%d')}")
    print("=" * 50)
    
    issues = []
    issues += audit_structure()
    issues += audit_filing_rules_compliance()
    sync_capabilities()
    issues += audit_triggers_coverage()
    run_git_audit()
    
    print("\n" + "=" * 50)
    if issues:
        print(f"⚠️ 发现 {len(issues)} 类结构性问题，建议修复")
    else:
        print("✅ 季度审计通过")
        update_filing_rules()
    
    return 0 if not issues else 1

def run(cmd):
    import subprocess
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30, cwd=MEMORY_ROOT)
        return r.returncode == 0, r.stdout, r.stderr
    except Exception as e:
        return False, "", str(e)

if __name__ == "__main__":
    import sys
    import re
    sys.exit(main())