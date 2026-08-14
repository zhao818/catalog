#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
记忆仓库自动化维护脚本
启动时运行：python catalog/scripts/maintenance.py
"""
import os
import sys
import json
import subprocess
from pathlib import Path
from datetime import datetime, timedelta

MEMORY_ROOT = Path(os.environ.get("MEMORY_ROOT", Path.home() / "claude-memory"))
CATALOG_SCRIPTS = Path(__file__).parent

def run(cmd, cwd=None, capture=True):
    """运行命令，返回 (success, stdout, stderr)"""
    try:
        result = subprocess.run(
            cmd, shell=True, cwd=cwd or MEMORY_ROOT,
            capture_output=capture, text=True, timeout=120
        )
        return result.returncode == 0, result.stdout.strip(), result.stderr.strip()
    except subprocess.TimeoutExpired:
        return False, "", "timeout"
    except Exception as e:
        return False, "", str(e)

def check_mnemosyne_index():
    """检查并增量更新 Mnemosyne 向量索引"""
    print("🔍 检查 Mnemosyne 向量索引...")
    index_script = CATALOG_SCRIPTS / "memory_index.py"
    if not index_script.exists():
        print("  ⚠️ memory_index.py 不存在，跳过")
        return True
    
    ok, out, err = run(f"python {index_script} --incremental")
    if ok:
        print(f"  ✅ 向量索引更新完成: {out[:80]}")
    else:
        print(f"  ⚠️ 向量索引更新失败: {err[:120]}")
    return ok

def check_triggers_sync():
    """检查 TRIGGERS.md 是否与 MEMORY.md 同步"""
    print("🔍 检查 TRIGGERS.md 路由表...")
    triggers = MEMORY_ROOT / "TRIGGERS.md"
    memory = MEMORY_ROOT / "MEMORY.md"
    
    if not triggers.exists() or not memory.exists():
        print("  ⚠️ 核心文件缺失")
        return False
    
    # 简单检查：MEMORY.md 里的文件是否都在 TRIGGERS.md 被引用
    mem_content = memory.read_text(encoding="utf-8")
    trig_content = triggers.read_text(encoding="utf-8")
    
    # 提取 MEMORY.md 里的文件路径
    import re
    mem_files = set(re.findall(r'\[([^\]]+)\]\(([^)]+\.md)\)', mem_content))
    missing = []
    for name, path in mem_files:
        if path not in trig_content and not path.startswith("http"):
            missing.append(path)
    
    if missing:
        print(f"  ⚠️ {len(missing)} 个文件未在 TRIGGERS.md 路由: {missing[:5]}...")
    else:
        print("  ✅ TRIGGERS.md 路由完整")
    return len(missing) == 0

def check_quarterly_audit():
    """检查是否需要季度审计（>90天）"""
    print("🔍 检查季度审计...")
    filing_rules = MEMORY_ROOT / "FILING-RULES.md"
    if not filing_rules.exists():
        return True
    
    content = filing_rules.read_text(encoding="utf-8")
    import re
    match = re.search(r"上次季度审计:\s*(\d{4}-\d{2}-\d{2})", content)
    if not match:
        print("  ⚠️ 无审计记录，建议跑一次")
        return False
    
    last_audit = datetime.strptime(match.group(1), "%Y-%m-%d")
    days = (datetime.now() - last_audit).days
    if days > 90:
        print(f"  ⚠️ 距上次季度审计 {days} 天 (>90)，建议执行审计")
        print("     运行: python catalog/scripts/audit_quarterly.py")
        return False
    else:
        print(f"  ✅ 季度审计正常（{days} 天前）")
    return True

def check_monthly_check():
    """检查是否需要月度检查（>30天）"""
    print("🔍 检查月度检查...")
    filing_rules = MEMORY_ROOT / "FILING-RULES.md"
    if not filing_rules.exists():
        return True
    
    content = filing_rules.read_text(encoding="utf-8")
    import re
    match = re.search(r"上次月度检查:\s*(\d{4}-\d{2}-\d{2})", content)
    if not match:
        print("  ⚠️ 无月度检查记录")
        return False
    
    last_check = datetime.strptime(match.group(1), "%Y-%m-%d")
    days = (datetime.now() - last_check).days
    if days > 30:
        print(f"  ⚠️ 距上次月度检查 {days} 天 (>30)，建议执行检查")
        print("     运行: python catalog/scripts/audit_monthly.py")
        return False
    else:
        print(f"  ✅ 月度检查正常（{days} 天前）")
    return True

def check_git_status():
    """检查 Git 状态（未推送/未暂存）"""
    print("🔍 检查 Git 同步状态...")
    ok, out, _ = run("git status --porcelain")
    if not ok:
        print("  ⚠️ Git 状态检查失败")
        return False
    
    if out.strip():
        print(f"  ⚠️ 有未提交变更:\n{out[:200]}")
        return False
    else:
        print("  ✅ 工作区干净")
    
    ok, out, _ = run("git log --oneline -1")
    if ok:
        print(f"  最近提交: {out}")
    return True

def update_filing_rules_timestamp(check_type):
    """更新 FILING-RULES.md 的时间戳"""
    filing_rules = MEMORY_ROOT / "FILING-RULES.md"
    if not filing_rules.exists():
        return
    
    content = filing_rules.read_text(encoding="utf-8")
    today = datetime.now().strftime("%Y-%m-%d")
    import re
    if check_type == "monthly":
        content = re.sub(
            r"上次月度检查:\s*\d{4}-\d{2}-\d{2}",
            f"上次月度检查: {today}",
            content
        )
    elif check_type == "quarterly":
        content = re.sub(
            r"上次季度审计:\s*\d{4}-\d{2}-\d{2}",
            f"上次季度审计: {today}",
            content
        )
    filing_rules.write_text(content, encoding="utf-8")

def main():
    print(f"🚀 记忆仓库自动化维护 - {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"📁 仓库根目录: {MEMORY_ROOT}")
    print("=" * 50)
    
    checks = [
        ("Git 同步", check_git_status),
        ("向量索引", check_mnemosyne_index),
        ("路由表完整性", check_triggers_sync),
        ("月度检查", check_monthly_check),
        ("季度审计", check_quarterly_audit),
    ]
    
    results = {}
    for name, fn in checks:
        try:
            results[name] = fn()
        except Exception as e:
            print(f"  ❌ {name} 检查异常: {e}")
            results[name] = False
        print()
    
    # 汇总
    failed = [k for k, v in results.items() if not v]
    if failed:
        print(f"⚠️ 共 {len(failed)} 项需要关注: {', '.join(failed)}")
        print("\n建议执行:")
        if "月度检查" in failed:
            print("  python catalog/scripts/audit_monthly.py")
        if "季度审计" in failed:
            print("  python catalog/scripts/audit_quarterly.py")
        if "Git 同步" in failed:
            print("  git add -A && git commit -m 'auto: maintenance sync' && git push")
        return 1
    else:
        print("✅ 所有检查通过，记忆仓库状态良好")
        return 0

if __name__ == "__main__":
    sys.exit(main())