"""
DeepSeek Web 搜索 — Playwright 控 chat.deepseek.com + 反检测三层
接口兼容 yuanbao_search.search() → 管线直接替换
"""
import os, sys, json, time, re, argparse, random

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

# 反检测三层所在的真实目录
_BLOG_SCRIPTS = os.path.join("H:", "world-corner-blog", "scripts")
if os.path.isdir(_BLOG_SCRIPTS) and _BLOG_SCRIPTS not in sys.path:
    sys.path.insert(0, _BLOG_SCRIPTS)

# 复用 base.py 反检测
try:
    from platforms.base import SessionPersona
except ImportError:
    class SessionPersona:
        name = "normal"
        viewport = (1440, 900)
        delay_profile = "normal"
        typing_speed = (20, 60)
        error_rate = 0.02

DS_URL = "https://chat.deepseek.com/"
TIMEOUT = 180_000

STATE_FILE = os.path.join(os.path.expanduser("~"), ".claude", "deepseek-state.json")

def log(msg):
    print(f"[ds-web] {msg}", file=sys.stderr)


def search(query: str, headless: bool = True, raw: bool = False, model: str = None) -> dict:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"ok": False, "error": "pip install playwright"}

    persona = SessionPersona()
    log(f"人格: {persona.name} viewport={persona.viewport}")

    def human_delay(a=None, b=None):
        if persona.delay_profile == "gamma":
            time.sleep(random.gammavariate(1.5, 0.5))
        elif persona.delay_profile == "exponential":
            time.sleep(random.expovariate(1.0) + 0.3)
        else:
            time.sleep(random.uniform(a or 0.3, b or 1.2))

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=headless,
            args=['--disable-blink-features=AutomationControlled', '--no-sandbox'],
        )
        # 加载持久化登录态
        if os.path.exists(STATE_FILE):
            ctx = browser.new_context(
                locale="zh-CN",
                viewport={"width": persona.viewport[0], "height": persona.viewport[1]},
                storage_state=STATE_FILE,
            )
        else:
            ctx = browser.new_context(
                locale="zh-CN",
                viewport={"width": persona.viewport[0], "height": persona.viewport[1]},
            )
        page = ctx.new_page()

        # ── Layer 1: 反检测脚本 ──
        page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
            Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh', 'en']});
        """)

        # ── Layer 2: 随机视口 ──
        w, h = persona.viewport
        page.set_viewport_size({"width": w, "height": h})

        try:
            log("打开 DeepSeek...")
            page.goto(DS_URL, timeout=30000)
            page.wait_for_load_state("networkidle")
            human_delay(2, 4)

            # ── 关弹窗 ──
            for _ in range(5):
                page.keyboard.press("Escape")
                time.sleep(0.3)
            for txt in ["我知道了", "关闭", "稍后再说", "跳过", "确定"]:
                try:
                    btn = page.locator(f'button:has-text("{txt}"), span:has-text("{txt}")').first
                    if btn.count() > 0 and btn.is_visible(timeout=500):
                        btn.click()
                        time.sleep(0.8)
                except:
                    pass
            page.mouse.click(random.randint(50, 200), random.randint(50, 200))

            # ── 找输入框 ──
            input_sel = 'textarea[placeholder*="DeepSeek"]'
            try:
                page.wait_for_selector(input_sel, timeout=10000)
            except:
                for s in ['textarea', '[class*="27c9245"]', '[role="textbox"]']:
                    if page.locator(s).count() > 0:
                        input_sel = s
                        break
            log(f"输入框: {input_sel}")

            # ── Layer 3: 人格化输入 ──
            el = page.locator(input_sel).first
            try:
                el.click(timeout=5000)
            except:
                page.evaluate(f"document.querySelector('{input_sel}')?.focus()")
            human_delay(0.3, 0.7)

            # textarea 可以直接 fill（不像 contenteditable）
            el.fill("")
            human_delay(0.1, 0.3)
            el.fill(query)
            human_delay(0.5, 1.0)

            # ── 发送 ──
            page.keyboard.press("Enter")
            log(f"已发送: {query[:60]}")

            # ── 等待回答 ──
            log("等待回答...")
            answer = ""
            prev = ""
            stable = 0
            start = time.time()

            while time.time() - start < TIMEOUT / 1000:
                time.sleep(2)
                elapsed = time.time() - start

                # 提取 AI 回答
                text = ""
                msgs = page.locator('[class*="ds-message"]')
                n = msgs.count()
                if n > 0:
                    try:
                        text = msgs.nth(n - 1).inner_text().strip()
                    except:
                        pass

                # 还在生成？
                still_gen = False
                try:
                    for s in ['[class*="stop"]', 'button:has-text("停止")']:
                        if page.locator(s).first.is_visible():
                            still_gen = True
                            break
                except:
                    pass

                if text and not still_gen and len(text) > 15:
                    if text == prev:
                        stable += 1
                        if stable >= 2:
                            answer = text
                            break
                    else:
                        stable = 0
                        prev = text

                if elapsed % 15 < 2:
                    log(f"生成中: {len(text)}字, {elapsed:.0f}s")

        except Exception as e:
            try:
                page.screenshot(path=os.path.expanduser("~/Desktop/ds-error.png"))
                log("错误截图: ~/Desktop/ds-error.png")
            except:
                pass
            browser.close()
            return {"ok": False, "error": f"异常: {e}"}

        browser.close()

    if not answer:
        return {"ok": False, "error": "未能提取回答"}

    answer = re.sub(r'停止生成|复制|点赞|踩', '', answer).strip()
    answer = re.sub(r'\n{3,}', '\n\n', answer)
    log(f"ok ({elapsed:.0f}s, {len(answer)}字)")

    if raw:
        print(answer)
    return {"ok": True, "answer": answer, "model": "deepseek"}


def main():
    parser = argparse.ArgumentParser(description="DeepSeek Web 搜索")
    parser.add_argument("query", nargs="?")
    parser.add_argument("-r", "--raw", action="store_true")
    parser.add_argument("-j", "--json", action="store_true")
    parser.add_argument("--no-headless", action="store_true")
    args = parser.parse_args()

    if not args.query:
        if not sys.stdin.isatty():
            args.query = sys.stdin.read().strip()
        else:
            print("用法: python deepseek_search.py '问题'")
            return

    result = search(args.query, headless=not args.no_headless)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.raw:
        if result.get("ok"):
            print(result["answer"])
    else:
        if result.get("ok"):
            print(result["answer"])
        else:
            print(f"ERROR: {result.get('error')}", file=sys.stderr)


if __name__ == "__main__":
    main()