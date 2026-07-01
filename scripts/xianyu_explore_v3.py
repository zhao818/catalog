#!/usr/bin/env python3
"""v3: Deep exploration of goofish.com/publish — interactive DOM probing"""
import asyncio, json, sys, os, re
from datetime import datetime

try:
    from playwright.async_api import async_playwright
except ImportError:
    print("[FATAL] playwright not installed")
    sys.exit(1)

URL = "https://www.goofish.com/publish"
OUT_DIR = r"C:\Users\zhaot"

COOKIES = [
    {"name": "_m_h5_tk_enc", "value": "ac6b601a4b726b5bb0d81bb5362b7501", "domain": ".goofish.com", "path": "/"},
    {"name": "xlly_s", "value": "1", "domain": ".goofish.com", "path": "/"},
    {"name": "_m_h5_tk", "value": "898bd02ef6de50e7bf41d1bc325905e4_1782563638349", "domain": ".goofish.com", "path": "/"},
    {"name": "_tb_token_", "value": "7313ae6beb383", "domain": ".goofish.com", "path": "/"},
    {"name": "t", "value": "4d169befc2c23dd67b2188c9f1909ae9", "domain": ".goofish.com", "path": "/"},
    {"name": "unb", "value": "2602476853", "domain": ".goofish.com", "path": "/"},
    {"name": "tracknick", "value": "%E6%B6%A6%E7%94%9F%E6%B3%BD%E5%B9%B3", "domain": ".goofish.com", "path": "/"},
]

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

def ts():
    return datetime.now().strftime("%H:%M:%S")

def log(msg):
    sys.stdout.write(f"[{ts()}] {msg}\n")
    sys.stdout.flush()

def save_file(name, content):
    path = os.path.join(OUT_DIR, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    log(f"Saved: {path}")

async def js(page, code):
    """Run JS and return result"""
    return await page.evaluate(code)

async def main():
    browser = None
    try:
        playwright = await async_playwright().start()
        browser = await playwright.chromium.launch(headless=True, args=[
            "--disable-blink-features=AutomationControlled",
            "--disable-features=IsolateOrigins,site-per-process",
        ])
        context = await browser.new_context(
            viewport={"width": 1280, "height": 900},
            user_agent=UA,
        )
        for c in COOKIES:
            await context.add_cookies([c])

        page = await context.new_page()

        log("Navigating to publish page...")
        await page.goto(URL, wait_until="networkidle", timeout=60000)
        log(f"URL after nav: {page.url}")

        # Wait extra for SPA hydration
        await asyncio.sleep(5)

        # Check if redirected to login
        if "login" in page.url.lower() or "passport" in page.url.lower():
            log(f"REDIRECTED TO LOGIN: {page.url}")
            # Save HTML for debug
            html = await page.content()
            save_file("xianyu_login_debug.html", html)
            return

        log("Page loaded. Starting deep exploration...")

        # ========== PHASE 1: Visible text ==========
        log("--- PHASE 1: Visible text ---")
        visible_text = await js(page, "() => (document.body ? document.body.innerText : 'NO BODY').substring(0, 3000)")
        print(visible_text)
        save_file("xianyu_publish_text.txt", visible_text)

        # ========== PHASE 2: Screenshot ==========
        log("--- PHASE 2: Screenshot ---")
        await page.screenshot(path=os.path.join(OUT_DIR, "xianyu_publish_v3.png"), full_page=True)
        log("Screenshot saved")

        # ========== PHASE 3: Search ALL form-related elements ==========
        log("--- PHASE 3: Form element search ---")

        # 3a: Check for ant-form
        ant_form = await js(page, """() => {
            const f = document.querySelector('.ant-form');
            return f ? {found: true, innerHTML_len: f.innerHTML.length, visible: f.offsetWidth > 0} : {found: false};
        }""")
        log(f".ant-form: {json.dumps(ant_form)}")

        # 3b: Check for any <form>
        form_tag = await js(page, """() => {
            const f = document.querySelector('form');
            return f ? {found: true, innerHTML_len: f.innerHTML.length, visible: f.offsetWidth > 0, id: f.id, className: f.className} : {found: false};
        }""")
        log(f"<form>: {json.dumps(form_tag)}")

        # 3c: Check for modals/drawers
        modal_info = await js(page, """() => {
            const modals = [];
            document.querySelectorAll('.ant-modal, .ant-drawer, .ant-dialog, [role="dialog"]').forEach(el => {
                modals.push({className: el.className, visible: el.offsetWidth > 0, text_preview: (el.innerText || '').substring(0, 200)});
            });
            return modals;
        }""")
        log(f"Modals/Dialogs: {json.dumps(modal_info, ensure_ascii=False)}")

        # 3d: Check for cascaders
        cascader_info = await js(page, """() => {
            const cascaders = [];
            document.querySelectorAll('.ant-cascader, [class*="cascader"], [class*="category"], [class*="region"], [class*="location"]').forEach(el => {
                if (el.offsetWidth > 0) {
                    cascaders.push({tag: el.tagName, className: el.className, placeholder: el.getAttribute('placeholder')||'', text: (el.innerText||'').substring(0, 80)});
                }
            });
            return cascaders;
        }""")
        log(f"Cascaders: {json.dumps(cascader_info, ensure_ascii=False)}")

        # 3e: Check for iframes
        iframe_info = await js(page, """() => {
            const iframes = [];
            document.querySelectorAll('iframe').forEach(el => {
                iframes.push({src: el.src, id: el.id, className: el.className, visible: el.offsetWidth > 0});
            });
            return iframes;
        }""")
        log(f"Iframes: {json.dumps(iframe_info, ensure_ascii=False)}")

        # 3f: F12 coordinate scan — find ALL visible inputs, textareas, contenteditables, buttons
        log("--- PHASE 3f: F12 coordinate scan ---")
        coord_scan = await js(page, """() => {
            const results = [];
            document.querySelectorAll('input, textarea, button, [contenteditable="true"], select, .ant-select, .ant-cascader, .ant-picker, .ant-radio-group, .ant-checkbox-wrapper, .ant-switch').forEach((el, i) => {
                const r = el.getBoundingClientRect();
                if (r.width > 0 && r.height > 0) {
                    const label = el.closest('.ant-form-item')?.querySelector('.ant-form-item-label label')?.textContent?.trim() || '';
                    results.push({
                        i, tag: el.tagName,
                        type: el.type || '',
                        placeholder: el.getAttribute('placeholder') || '',
                        text: (el.innerText || el.textContent || '').slice(0, 60).trim(),
                        label,
                        className: (el.className?.toString() || '').slice(0, 80),
                        pos: [Math.round(r.x), Math.round(r.y)],
                        size: [Math.round(r.width), Math.round(r.height)],
                        contenteditable: el.getAttribute('contenteditable') === 'true',
                    });
                }
            });
            return results;
        }""")
        log(f"F12 scan found {len(coord_scan)} visible elements")
        for el in coord_scan:
            label = el.get('label','') or el.get('placeholder','') or el.get('text','') or '(no label)'
            log(f"  [{el['i']}] {el['tag']}.{el.get('className','')[:40]} type={el['type']} placeholder=\"{el['placeholder'][:50]}\" text=\"{el['text'][:40]}\" label=\"{label}\" pos={el['pos']} size={el['size']}")
        save_file("xianyu_coord_scan.json", json.dumps(coord_scan, ensure_ascii=False, indent=2))

        # ========== PHASE 4: Interactive test ==========
        log("--- PHASE 4: Interactive testing ---")

        # Try typing in contenteditable (description)
        ce_divs = await js(page, """() => {
            const results = [];
            document.querySelectorAll('[contenteditable="true"]').forEach((el, i) => {
                const r = el.getBoundingClientRect();
                if (r.width > 0) results.push({i, pos: [r.x, r.y], size: [r.width, r.height]});
            });
            return results;
        }""")
        log(f"ContentEditable divs: {json.dumps(ce_divs)}")

        if ce_divs:
            first_ce = page.locator('[contenteditable="true"]').first
            await first_ce.click()
            await first_ce.fill("测试描述文字123")
            log("Typed test text in description area")
            await asyncio.sleep(2)
            # Check if new fields appeared
            new_count = await js(page, """() => document.querySelectorAll('input:not([type="hidden"]), textarea, [contenteditable="true"]').length""")
            log(f"After typing: {new_count} visible form elements")

        # Try clicking around near the center of the page
        log("Clicking center of page to trigger any lazy-loaded content...")
        await page.mouse.click(640, 450)
        await asyncio.sleep(2)

        # Try finding "发布" button and clicking it
        publish_btn = await js(page, """() => {
            const btns = [];
            document.querySelectorAll('button, [role="button"], a').forEach(el => {
                const txt = (el.innerText || '').trim();
                if (txt.includes('发布') || txt.includes('发布闲置') || txt.includes('立即发布') || txt.includes('下一步')) {
                    const r = el.getBoundingClientRect();
                    btns.push({text: txt, pos: [r.x, r.y], visible: r.width > 0, className: el.className?.toString()});
                }
            });
            return btns;
        }""")
        log(f"Publish buttons found: {json.dumps(publish_btn, ensure_ascii=False)}")

        # ========== PHASE 5: Search for specific keywords in DOM ==========
        log("--- PHASE 5: Keyword search ---")
        for keyword in ["标题", "title", "分类", "category", "所在地", "location", "地区", "region", "价格", "price", "描述", "desc", "图片", "image", "品牌", "brand", "成色", "新旧", "condition", "原价", "original", "运费", "freight", "包邮"]:
            elements = await js(page, f"""() => {{
                const results = [];
                const kw = "{keyword}";
                document.querySelectorAll('*').forEach(el => {{
                    if (el.children.length === 0 && el.textContent && el.textContent.includes(kw) && el.offsetWidth > 0) {{
                        results.push({{tag: el.tagName, text: el.textContent.trim().slice(0, 80), className: el.className?.toString()?.slice(0, 60)}});
                    }}
                }});
                return results.slice(0, 5);
            }}""")
            if elements:
                log(f"  Keyword '{keyword}': {len(elements)} matches, first: {json.dumps(elements[0], ensure_ascii=False)}")

        # ========== PHASE 6: Full DOM structure dump ==========
        log("--- PHASE 6: Form-related DOM structure ---")
        dom_summary = await js(page, """() => {
            const summary = {};

            // Find all elements with class containing 'form'
            const formClasses = new Set();
            document.querySelectorAll('[class]').forEach(el => {
                const cn = el.className?.toString() || '';
                const words = cn.split(/\\s+/);
                words.forEach(w => {
                    if (w.toLowerCase().includes('form') || w.toLowerCase().includes('input') || w.toLowerCase().includes('field')) {
                        formClasses.add(w);
                    }
                });
            });
            summary.form_related_classes = [...formClasses].sort();

            // Structure of body
            const body = document.body;
            if (body) {
                const topChildren = [];
                for (const child of body.children) {
                    topChildren.push({
                        tag: child.tagName,
                        id: child.id || '',
                        className: (child.className?.toString() || '').slice(0, 100),
                        childCount: child.children.length,
                        textPreview: (child.innerText || '').slice(0, 80),
                    });
                }
                summary.body_children = topChildren;
            }

            // Check for React root
            const root = document.getElementById('root') || document.getElementById('app') || document.getElementById('__next');
            if (root) {
                summary.root = {id: root.id, childCount: root.children.length};
            }

            return summary;
        }""")
        log(f"DOM summary: {json.dumps(dom_summary, ensure_ascii=False, indent=2)}")

        # ========== PHASE 7: Save full HTML ==========
        html = await page.content()
        save_file("xianyu_publish_full.html", html)
        log(f"Full HTML saved ({len(html)} chars)")

        # ========== FINAL REPORT ==========
        print()
        print("=" * 60)
        print("DEEP EXPLORATION REPORT")
        print("=" * 60)
        print(f"Page URL: {page.url}")
        print(f"Login: {'OK' if 'login' not in page.url.lower() else 'NEEDS LOGIN'}")
        print(f"ant-form: {ant_form}")
        print(f"form tag: {form_tag}")
        print(f"Modals: {len(modal_info)}")
        print(f"Cascaders: {len(cascader_info)}")
        print(f"Iframes: {len(iframe_info)}")
        print(f"F12 visible elements: {len(coord_scan)}")
        print(f"Publish buttons: {len(publish_btn)}")
        print(f"ContentEditable divs: {len(ce_divs)}")
        print()
        print("Files saved:")
        print(f"  Screenshot: {os.path.join(OUT_DIR, 'xianyu_publish_v3.png')}")
        print(f"  Full HTML:  {os.path.join(OUT_DIR, 'xianyu_publish_full.html')}")
        print(f"  Visible text: {os.path.join(OUT_DIR, 'xianyu_publish_text.txt')}")
        print(f"  Coord scan: {os.path.join(OUT_DIR, 'xianyu_coord_scan.json')}")
        print("=" * 60)

    except Exception as e:
        log(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
    finally:
        if browser:
            await browser.close()
            log("Browser closed.")

if __name__ == "__main__":
    asyncio.run(main())
