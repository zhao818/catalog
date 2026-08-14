#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
月度检查：文件大小、重复、死链、过期内容
运行：python catalog/scripts/audit_monthly.py
"""
import os
import re
from pathlib import Path
from datetime import datetime

MEMORY_ROOT = Path(os.environ.get("MEMORY_ROOT", Path.home() / "claude-memory"))

def check_file_sizes():
    """检查单文件 >10KB 需拆分"""
    print("📏 检查文件大小...")
    large_files = []
    for md in MEMORY_ROOT.rglob("*.md"):
        size_kb = md.stat().st_size / 1024
        if size_kb > 10:
            large_files.append((md.relative_to(MEMORY_ROOT), round(size_kb, 1)))
    
    if large_files:
        print(f"  ⚠️ {len(large_files)} 个文件 >10KB，建议拆分:")
        for f, sz in large_files[:10]:
            print(f"    {f} ({sz} KB)")
    else:
        print("  ✅ 无超大文件")
    return large_files

def check_dead_links():
    """检查 Wiki 链接是否存在"""
    print("🔗 检查内部链接...")
    wiki_pattern = re.compile(r'\[\[([^\]]+)\]\]')
    dead = []
    
    for md in MEMORY_ROOT.rglob("*.md"):
        content = md.read_text(encoding="utf-8", errors="ignore")
        for match in wiki_pattern.findall(content):
            # [[path]] 或 [[path#anchor]] 或 [[alias|path]]
            target = match.split('|')[-1].split('#')[0].strip()
            if target.startswith('http'):
                continue
            target_path = (md.parent / target).resolve()
            if not target_path.exists():
                # 尝试相对仓库根目录
                target_path = (MEMORY_ROOT / target).resolve()
                if not target_path.exists():
                    dead.append((md.relative_to(MEMORY_ROOT), target))
    
    if dead:
        print(f"  ⚠️ {len(dead)} 个死链:")
        for src, tgt in dead[:10]:
            print(f"    {src} -> {tgt}")
    else:
        print("  ✅ 无死链")
    return dead

def check_duplicate_content():
    """简单检测重复度高的文件（同名/相似内容）"""
    print("🔍 检查疑似重复文件...")
    from collections import defaultdict
    name_map = defaultdict(list)
    for md in MEMORY_ROOT.rglob("*.md"):
        name_map[md.stem].append(md)
    
    dupes = {k: v for k, v in name_map.items() if len(v) > 1}
    if dupes:
        print(f"  ⚠️ {len(dupes)} 组同名文件:")
        for name, files in dupes.items():
            print(f"    {name}: {[f.relative_to(MEMORY_ROOT) for f in files]}")
    else:
        print("  ✅ 无同名文件")
    return dupes

def check_expired_content():
    """检查 valid_until / 过期标记"""
    print("📅 检查过期内容...")
    expired = []
    for md in MEMORY_ROOT.rglob("*.md"):
        content = md.read_text(encoding="utf-8", errors="ignore")
        # front matter 里的 valid_until
        match = re.search(r'valid_until:\s*(\d{4}-\d{2}-\d{2})', content)
        if match:
            exp = datetime.strptime(match.group(1), "%Y-%m-%d")
            if exp < datetime.now():
                expired.append((md.relative_to(MEMORY_ROOT), match.group(1)))
    
    if expired:
        print(f"  ⚠️ {len(expired)} 个已过期:")
        for f, d in expired:
            print(f"    {f} (过期: {d})")
    else:
        print("  ✅ 无过期内容")
    return expired

def update_filing_rules():
    """更新 FILING-RULES.md 时间戳"""
    filing = MEMORY_ROOT / "FILING-RULES.md"
    if not filing.exists():
        return
    content = filing.read_text(encoding="utf-8")
    today = datetime.now().strftime("%Y-%m-%d")
    content = re.sub(
        r"上次月度检查:\s*\d{4}-\d{2}-\d{2}",
        f"上次月度检查: {today}",
        content
    )
    filing.write_text(content, encoding="utf-8")
    print(f"  ✅ 更新月度检查时间: {today}")

def main():
    print(f"📋 月度审计 - {datetime.now().strftime('%Y-%m-%d')}")
    print("=" * 50)
    
    issues = []
    issues += check_file_sizes()
    issues += check_dead_links()
    issues += list(check_duplicate_content().values())
    issues += check_expired_content()
    
    print("\n" + "=" * 50)
    if issues:
        print(f"⚠️ 发现 {len(issues)} 类问题，建议处理后再提交")
    else:
        print("✅ 月度检查全通过")
        update_filing_rules()
    
    return 0 if not issues else 1

if __name__ == "__main__":
    import sys
    sys.exit(main())