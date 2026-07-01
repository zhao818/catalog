# -*- coding: utf-8 -*-
"""
Generate records by modifying document.xml inside .docx ZIP.
Template copied exactly — only text values changed.
Uses lxml for reliable element-level text replacement.
"""
import re, zipfile, copy
from datetime import datetime, timedelta
from lxml import etree
import openpyxl

EXCEL = r'D:\xwechat_files\wxid_loykl8g4hzri21_b325\msg\file\2026-06\见证取样需补资料.xlsx'
TEMPLATE = r'D:\xwechat_files\wxid_loykl8g4hzri21_b325\msg\file\2026-06\新增见证记录表模板.docx'
OUTPUT = r'D:\xwechat_files\wxid_loykl8g4hzri21_b325\msg\file\2026-06\见证取样记录_生成结果.docx'

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'


def to_date(v):
    if v is None: return None
    try:
        if isinstance(v, datetime): return v
        if isinstance(v, (int, float)): return datetime(1899, 12, 30) + timedelta(days=int(v))
    except:
        pass
    return None


# ── Read Excel ──
wb = openpyxl.load_workbook(EXCEL)
ws = wb['Sheet1']
rows = []
for r in ws.iter_rows(min_row=3, max_row=ws.max_row, values_only=True):
    b = str(r[1] or '').strip()
    s = str(r[3] or '').strip().replace('混沟凝土', '混凝土')
    if not b and not s: continue
    c = str(r[2] or '').strip()
    q = str(r[4] or '').strip().replace('，', '.').replace(',', '.').replace(' ', '')
    d = to_date(r[5])
    rows.append({
        'loc': f'{b} {c}'.strip(), 'loc_b': b,
        'sample': s, 'qty': q,
        'y': str(d.year) if d else '', 'm': str(d.month) if d else '', 'd': str(d.day) if d else '',
    })
print(f'Data: {len(rows)} rows')

# ── Read template ──
with zipfile.ZipFile(TEMPLATE, 'r') as z:
    doc_bytes = z.read('word/document.xml')
    all_names = z.namelist()

doc_root = etree.fromstring(doc_bytes)
body = doc_root.find(f'{{{W}}}body')
kids = list(body)

# Find first table and sectPr
tbl_idx = None
sect_idx = None
for i, k in enumerate(kids):
    tag = etree.QName(k).localname
    if tag == 'tbl' and tbl_idx is None: tbl_idx = i
    if tag == 'sectPr': sect_idx = i

preamble = kids[:tbl_idx]
template_tbl = kids[tbl_idx]
between = kids[tbl_idx + 1:sect_idx]
sectpr = kids[sect_idx]
print(f'Body: {len(kids)} kids, preamble={len(preamble)}, between={len(between)}')


def make_tbl(data):
    """Clone template table and fill data using lxml element operations."""
    # Deep-clone the table element
    tbl = copy.deepcopy(template_tbl)

    # Collect all <w:t> elements in the table
    all_wt = tbl.findall(f'.//{{{W}}}t')

    # ── 1. Sample name ──
    gm = re.match(r'(C\d+)', data['sample'])
    ng = gm.group(1) if gm else data['sample']
    nb = data['sample'][len(ng):] if gm else ''

    found_grade = False
    found_body = False
    in_sample_para = False
    for wt in all_wt:
        text = wt.text or ''

        if '样品名称' in text:
            in_sample_para = True
            continue
        if '取样数量' in text:
            in_sample_para = False
            continue

        if in_sample_para:
            # Replace grade C30 → new_grade
            if not found_grade and 'C30' in text:
                wt.text = text.replace('C30', ng)
                found_grade = True
                continue
            # Replace body 混凝土试压块 → new_body
            if not found_body and '混凝土试压块' in text:
                wt.text = text.replace('混凝土试压块', nb)
                found_body = True
                continue

    # ── 2. Location: 施工现场 → loc_b, then trim trailing spacer ──
    loc_run_idx = None
    for i, wt in enumerate(all_wt):
        if wt.text and '施工现场' in wt.text:
            wt.text = wt.text.replace('施工现场', data['loc_b'])
            loc_run_idx = i
            break

    # Find the spacer run after the location value and shrink it
    if loc_run_idx is not None:
        # The next run after location should be a spacer (all spaces)
        for j in range(loc_run_idx + 1, min(loc_run_idx + 3, len(all_wt))):
            spacer = all_wt[j]
            if spacer.text and spacer.text.strip() == '' and len(spacer.text) > 10:
                # This is the big spacer — reduce it
                # Template has 26 spaces. Keep at most 10 spaces to prevent wrapping.
                new_len = max(2, 30 - len(data['loc_b']))  # total target ~30 chars
                if new_len < len(spacer.text):
                    spacer.text = ' ' * new_len
                break

    # ── 3. Dates: find and replace digit groups ──
    # Look for patterns: [4-digit year] [年] [1-2 digit] [月] [1-2 digit] [日]
    wt_list = all_wt
    i = 0
    while i < len(wt_list) - 5:
        t0 = (wt_list[i].text or '').strip()
        t1 = (wt_list[i+1].text or '').strip()
        t2 = (wt_list[i+2].text or '').strip()
        t3 = (wt_list[i+3].text or '').strip()
        t4 = (wt_list[i+4].text or '').strip()
        t5 = (wt_list[i+5].text or '').strip()

        if (len(t0) == 4 and t0.isdigit() and t1 == '年' and
            t2.isdigit() and t3 == '月' and t4.isdigit() and t5 == '日'):
            wt_list[i].text = data['y']
            wt_list[i+2].text = data['m']
            wt_list[i+4].text = data['d']
            i += 6
            continue
        i += 1

    # ── 4. Quantity ──
    for wt in all_wt:
        if wt.text:
            m = re.match(r'^([\d.]+)m', wt.text.strip())
            if m:
                wt.text = wt.text.replace(m.group(1), data['qty'], 1)
                break

    # ── 5. Location field: fill spacer runs ──
    in_loc = False
    spacer_wts = []
    for wt in all_wt:
        text = wt.text or ''
        if '取样部位' in text:
            in_loc = True
            continue
        if in_loc and '样品产地' in text:
            break  # done collecting spacer runs
        if in_loc and text.strip() == '' and len(text) > 0:
            spacer_wts.append(wt)

    if spacer_wts:
        loc = data['loc']
        total = sum(len(w.text) for w in spacer_wts)
        if len(loc) <= total:
            rem = loc
            for w in spacer_wts:
                cap = len(w.text)
                chunk = rem[:cap]
                rem = rem[cap:]
                w.text = chunk.ljust(cap)
        else:
            # Too long: just distribute without truncation
            rem = loc
            for w in spacer_wts:
                cap = len(w.text)
                chunk = rem[:cap]
                rem = rem[cap:]
                w.text = chunk
            if rem:
                spacer_wts[-1].text = spacer_wts[-1].text.rstrip() + rem

    return tbl


# ── Build output ──
print(f'Generating {len(rows)} records...')
new_kids = list(preamble)
for i, row in enumerate(rows):
    if i % 20 == 0: print(f'  {i+1}/{len(rows)}...')
    new_kids.append(make_tbl(row))
new_kids.extend(between)
new_kids.append(copy.deepcopy(sectpr))

body.clear()
for k in new_kids:
    body.append(k)

# ── Write output ZIP ──
print(f'Writing {OUTPUT}...')
new_doc = etree.tostring(doc_root, encoding='UTF-8', xml_declaration=True, standalone=True)

with zipfile.ZipFile(TEMPLATE, 'r') as zin:
    with zipfile.ZipFile(OUTPUT, 'w', zipfile.ZIP_DEFLATED) as zout:
        for name in zin.namelist():
            if name == 'word/document.xml':
                zout.writestr(name, new_doc)
            else:
                zout.writestr(name, zin.read(name))

print(f'Done! {len(rows)} records generated.')
