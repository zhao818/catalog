#!/usr/bin/env python3
"""
全量合并 — 本地资产 + Hermes 技能 + Composio 工具 + 智能体
按原始分类结构输出 assets.json + agents.json
"""

import json, os, yaml, re, time, csv
from pathlib import Path
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERMES_SKILLS = r'C:\Users\zhaot\hermes-agent\skills'
CURRENT_ASSETS = os.path.join(ROOT, 'assets.json')
AGENTS_FILE = os.path.join(ROOT, 'agents.json')
OUTPUT_JSON = os.path.join(ROOT, 'assets.json')
OUTPUT_AGENTS = os.path.join(ROOT, 'agents.json')

def load_json(path):
    if os.path.isfile(path):
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    return []

def mtime_iso(path):
    try:
        return time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(path)))
    except:
        return ""

# ── 1. Local assets from existing scan ──
def get_local_assets():
    """直接从现有 assets.json 读本地资产（跳过 scanner 子进程）"""
    all_items = load_json(CURRENT_ASSETS)
    # Filter out agents that might be mixed in (they have their own category now)
    return [a for a in all_items if a.get('kind') != 'agent' and a.get('category', '其他') != '智能体']

# ── 2. Hermes skills scan ──
HERMES_CATEGORY_MAP = {
    'github': '开发工具', 'creative': '设计绘图', 'email': '通讯协作',
    'productivity': '效率工具', 'research': '搜索采集', 'devops': '系统运维',
    'media': '视频创作', 'software-development': 'AI开发', 'data-science': '数据分析',
    'note-taking': '效率工具', 'social-media': '内容发布', 'smart-home': '系统运维',
    'feeds': '搜索采集', 'gifs': '设计绘图', 'diagramming': '设计绘图',
    'gaming': '娱乐', 'mcp': '开发工具', 'mlops': 'AI开发', 'inference-sh': 'AI开发',
    'red-teaming': '安全', 'apple': '效率工具', 'domain': '其他',
    'dogfood': '其他', 'autonomous-ai-agents': 'AI开发',
}

def scan_hermes_skills():
    assets = []
    if not os.path.isdir(HERMES_SKILLS): return assets
    for group in sorted(os.listdir(HERMES_SKILLS)):
        gp = os.path.join(HERMES_SKILLS, group)
        if not os.path.isdir(gp) or group.startswith('.'): continue
        for skill in sorted(os.listdir(gp)):
            sp = os.path.join(gp, skill)
            if not os.path.isdir(sp) or skill.startswith('.'): continue
            smd = os.path.join(sp, 'SKILL.md')
            desc = ''
            if os.path.isfile(smd):
                with open(smd, 'r', encoding='utf-8', errors='replace') as f:
                    c = f.read(2000)
                fm = re.search(r'^---\s*\n(.*?)\n---', c, re.DOTALL)
                if fm:
                    meta = yaml.safe_load(fm.group(1))
                    desc = (meta.get('description') or '') if isinstance(meta, dict) else ''
                if not desc:
                    m = re.search(r'^#\s+.+\n\n(.+?)(?:\n|$)', c, re.MULTILINE)
                    if m: desc = m.group(1).strip()[:200]
            assets.append({
                'name': skill, 'type': 'skill', 'kind': 'skill',
                'category': f'Hermes/{group}',
                'path': sp, 'source': 'hermes-agent',
                'summary': desc[:120] if desc else f'Hermes 技能: {skill}',
                'description': desc,
                'tags': ['hermes', group, 'skill'], 'status': 'active',
                'last_modified': mtime_iso(smd) if os.path.isfile(smd) else '',
            })
    return assets

# ── 3. Composio categories ──
COMPOSIO_CATS = [
    ('Developer Tools', '开发工具'), ('Communication', '通讯协作'),
    ('Productivity', '效率工具'), ('Marketing', '内容发布'),
    ('Sales & CRM', '业务管理'), ('Finance', '财务管理'),
    ('HR', '人事管理'), ('Project Management', '项目管理'),
    ('AI & ML', 'AI开发'), ('Data & Analytics', '数据分析'),
    ('Design & Creative', '设计绘图'), ('DevOps', '系统运维'),
    ('File Storage', '文件管理'), ('Social Media', '内容发布'),
    ('E-commerce', '电商经营'), ('Customer Support', '客户支持'),
]

def gen_composio():
    assets = []
    for eng, chn in COMPOSIO_CATS:
        slug = eng.lower().replace(' & ', '-').replace(' ', '-')
        assets.append({
            'name': f'Composio · {chn}',
            'type': 'toolkit', 'kind': 'tool',
            'category': f'Composio/{eng}',
            'path': f'composio://{slug}',
            'summary': f'Composio {chn} 工具集（需 composio login 解锁完整列表）',
            'description': f'Composio 集成 {chn} 相关 API/SDK 工具。运行 composio login 后重新扫描获取详细工具列表。',
            'tags': ['composio', eng.lower(), 'toolkit'],
            'source': 'composio', 'status': 'wip',
            'status_detail': '需 composio login 解锁',
        })
    return assets

# ── Main ──
def main():
    # 1. Local
    print('📦 本地资产...', end=' ')
    local = get_local_assets()
    print(f'{len(local)} 项')

    # 2. Hermes
    print('🧠 Hermes 技能...', end=' ')
    hermes = scan_hermes_skills()
    print(f'{len(hermes)} 项')

    # 3. Composio
    print('🔌 Composio 工具...', end=' ')
    composio = gen_composio()
    print(f'{len(composio)} 分类')

    # 4. Merge
    all_items = local + hermes + composio

    # Dedup
    seen = set()
    deduped = []
    for a in all_items:
        key = f"{a.get('name','?')}|{a.get('category','其他')}"
        if key not in seen:
            seen.add(key)
            deduped.append(a)

    print(f'\n📊 总资产: {len(deduped)} 项')
    top = Counter(a.get('category','其他').split('/')[0] for a in deduped)
    for c, n in top.most_common(): print(f'  📁 {c}: {n}')

    with open(OUTPUT_JSON, 'w', encoding='utf-8') as f:
        json.dump(deduped, f, ensure_ascii=False, indent=2)
    print(f'✅ assets.json → {OUTPUT_JSON}')

    # CSV
    flat = ['type','name','kind','category','summary','status','source']
    with open(os.path.join(ROOT, 'assets.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=flat, extrasaction='ignore')
        w.writeheader()
        for a in deduped: w.writerow({k: a.get(k,'') for k in flat})
    print('✅ assets.csv 已保存')

    # Read agents from scanner_agents output (already in agents.json)
    agents = load_json(AGENTS_FILE)
    print(f'\n🤖 智能体: {len(agents)} 项 (agents.json 不动)')
    for a in agents:
        print(f'  {a.get("icon","")} {a.get("name","")}')

if __name__ == '__main__':
    main()
