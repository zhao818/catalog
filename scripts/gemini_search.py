"""
Gemini Web 搜索 — Playwright 控 gemini.google.com + 反检测三层
接口兼容 deepseek_search.search() → 管线直接替换
"""
import json
import os
import random
import re
import sys
import time
from argparse import ArgumentParser
from typing import Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

_BLOG_SCRIPTS = os.path.join("H:", "world-corner-blog", "scripts")
if os.path.isdir(_BLOG_SCRIPTS) and _BLOG_SCRIPTS not in sys.path:
    sys.path.insert(0, _BLOG_SCRIPTS)

try:
    from platforms.base import SessionPersona
except ImportError:
    class SessionPersona:
        name = "normal"
        viewport = (1440, 900)
        delay_profile = "normal"
        typing_speed = (20, 60)
        error_rate = 0.02

# ── 常量 ──
GEMINI_URL = "https://gemini.google.com/app"
TIMEOUT = 300_000  # 毫秒（5分钟——Gemini 生成较慢）
STATE_FILE = os.path.join(os.path.expanduser("~"), ".claude", "gemini-state.json")

# 反检测脚本（比豆包更激进——Google 反爬更强）
STEALTH_SCRIPT = """\
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh', 'en']});
// Chrome 特有的属性
Object.defineProperty(navigator, 'hardwareConcurrency', {get: () => 8});
Object.defineProperty(navigator, 'deviceMemory', {get: () => 8});
// 覆盖 chrome 对象
window.chrome = { runtime: {} };
// 覆盖 Permissions
const origQuery = Permissions.prototype.query;
Permissions.prototype.query = function(desc) {
    if (desc.name === 'notifications') return Promise.resolve({state: 'prompt'});
    return origQuery.call(this, desc);
};
"""

# 输入框选择器（按优先级排序 — Gemini 常用 contenteditable）
INPUT_SELECTORS = [
    '[contenteditable="true"]',
    '[role="textbox"]',
    'textarea',
    '[class*="input"]',
    '[class*="prompt"]',
]

# 关闭按钮文案
DISMISS_TEXTS = ["Stay signed out", "拒绝", "取消", "关闭", "Got it", "I agree", "Accept all"]

# 发送按钮 aria-label / 选择器
SEND_SELECTORS = [
    'button[aria-label*="Send"]',
    'button[aria-label*="send"]',
    'button[aria-label*="发送"]',
    'button svg[class*="send"]',
    'button:has(svg)',
    'button[class*="send"]',
]

# 生成中标志
GEN_INDICATORS = [
    'button[aria-label*="Stop"]',
    'button[aria-label*="stop"]',
    'button[aria-label*="停止"]',
    'button[class*="stop"]',
    '[class*="generating"]',
    '[class*="streaming"]',
]

# 验证码关键词
CAPTCHA_KEYWORDS = [
    "unusual traffic", "verify", "captcha", "不是机器人",
    "I'm not a robot", "reCAPTCHA", "安全检查",
]


def _fallback_deepseek(query: str) -> dict:
    """Gemini 不可用时降级到 DeepSeek"""
    try:
        from deepseek_search import search as ds_search_fn
        log("降级: 调用 DeepSeek 搜索...")
        return ds_search_fn(query)
    except ImportError:
        return {"ok": False, "error": "Gemini 验证/登录失败 + DeepSeek 不可用"}


def log(msg: str) -> None:
    """日志，输出到 stderr"""
    print(f"[gm-web] {msg}", file=sys.stderr)


def _human_delay(persona, a: Optional[float] = None, b: Optional[float] = None) -> None:
    """人格化的随机延迟，模拟人类操作节奏"""
    if persona.delay_profile == "gamma":
        wait = random.gammavariate(1.5, 0.5)
    elif persona.delay_profile == "exponential":
        wait = random.expovariate(1.0) + 0.3
    else:
        wait = random.uniform(a or 0.3, b or 1.2)
    time.sleep(max(0.1, min(wait, 5.0)))  # clamp 防极端值


def _extract_answer(page) -> str:
    """从 Gemini 页面提取 AI 回答文本"""
    return page.evaluate("""() => {
        // Gemini 的回答容器通常带 model-response 类或 data-message-id
        const selectors = [
            'model-response', '[class*="model-response"]',
            '[class*="response-content"]',
            '[class*="conversation"] [class*="message"]:last-child',
            '[class*="conversation"] [class*="response"]:last-child',
        ];

        for (const sel of selectors) {
            const el = document.querySelector(sel);
            if (!el) continue;
            const t = el.innerText?.trim();
            if (t && t.length > 20) return t;
        }

        // 兜底：取对话区最后一个非用户消息
        const conv = document.querySelector('[class*="conversation"], [role="region"]');
        if (conv) {
            const all = [...conv.querySelectorAll('div[class*="message"], div[class*="response"], div[class*="reply"]')];
            for (let i = all.length - 1; i >= 0; i--) {
                const text = all[i].innerText?.trim();
                const cls = all[i].className || '';
                if (text && text.length > 20 && !cls.includes('user')) return text;
            }
        }
        return '';
    }""") or ""


def _is_generating(page) -> bool:
    """检测 Gemini 是否仍在生成回答"""
    try:
        # Gemini 生成时停止按钮可见（最可靠）
        for s in ['button[aria-label*="Stop"]', 'button[aria-label*="stop"]']:
            if page.locator(s).first.is_visible(timeout=200):
                return True
        return False
    except Exception:
        pass
    return False


def _dismiss_popups(page) -> None:
    """尝试关闭弹窗/对话框"""
    for _ in range(5):
        page.keyboard.press("Escape")
        time.sleep(0.3)
    for txt in DISMISS_TEXTS:
        try:
            btn = page.locator(f'button:has-text("{txt}"), span:has-text("{txt}")').first
            if btn.count() > 0 and btn.is_visible(timeout=500):
                btn.click()
                time.sleep(0.8)
        except Exception:
            pass
    page.mouse.click(random.randint(50, 200), random.randint(50, 200))


def _clean_answer(text: str) -> str:
    """清理回答中的 UI 噪音"""
    # Gemini 有时会在回答末尾加 "Show drafts" / "Show related" 等
    text = re.sub(r'Show drafts|Show related|Show more|展开|收起', '', text).strip()
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def _find_input(page) -> Optional[str]:
    """定位输入框选择器"""
    for s in INPUT_SELECTORS:
        try:
            if page.locator(s).count() > 0:
                return s
        except Exception:
            pass
    return None


def _has_captcha(page) -> bool:
    """检测页面是否有验证码"""
    html = page.evaluate("() => document.body?.innerText || ''")
    return any(kw.lower() in html.lower() for kw in CAPTCHA_KEYWORDS)


def _is_logged_in(page) -> bool:
    """检测是否已登录 Gemini"""
    return page.evaluate("""() => {
        const text = document.body?.innerText || '';
        // 未登录标志
        if (text.includes('Sign in') && text.includes('Google')) return false;
        // 已登录常见标志：有输入框或聊天界面
        const input = document.querySelector('[contenteditable="true"], [role="textbox"], textarea');
        if (input) return true;
        // 有对话历史
        if (document.querySelector('[class*="conversation"], [class*="chat"]')) return true;
        return false;
    }""")


def search(query: str, headless: bool = True, raw: bool = False) -> dict:
    """Gemini 搜索主入口

    Args:
        query: 搜索问题
        headless: 是否无头模式
        raw: 是否直接打印结果

    Returns:
        {"ok": True, "answer": str, "model": "gemini"} 或
        {"ok": False, "error": str}
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"ok": False, "error": "pip install playwright"}

    persona = SessionPersona()
    log(f"人格: {persona.name} viewport={persona.viewport}")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=headless,
            args=[
                '--disable-blink-features=AutomationControlled',
                '--no-sandbox',
                '--disable-features=IsolateOrigins,site-per-process',
            ],
        )

        # 加载持久化登录态
        ctx_kwargs = {
            "locale": "zh-CN",
            "viewport": {"width": persona.viewport[0], "height": persona.viewport[1]},
            "user_agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
        }
        if os.path.exists(STATE_FILE):
            ctx_kwargs["storage_state"] = STATE_FILE
            log("已加载登录态 Cookie")

        ctx = browser.new_context(**ctx_kwargs)
        page = ctx.new_page()

        # ── Layer 1: 反检测脚本 ──
        page.add_init_script(STEALTH_SCRIPT)

        # ── Layer 2: 视口 ──
        w, h = persona.viewport
        page.set_viewport_size({"width": w, "height": h})

        try:
            log("打开 Gemini...")
            page.goto(GEMINI_URL, timeout=60000)
            try:
                page.wait_for_load_state("networkidle", timeout=20000)
            except Exception:
                pass
            _human_delay(persona, 3, 6)

            # ── 验证码检测 ──
            if _has_captcha(page):
                log("检测到验证码，降级到 DeepSeek...")
                browser.close()
                return _fallback_deepseek(query)

            # ── 登录检测 ──
            if not os.path.exists(STATE_FILE) or not _is_logged_in(page):
                log("未登录，降级到 DeepSeek...")
                log("提示: 先运行 --save-state 手动登录后重试")
                browser.close()
                return _fallback_deepseek(query)

            # ── 关弹窗 ──
            _dismiss_popups(page)

            # ── 找输入框 ──
            input_sel = _find_input(page)
            if not input_sel:
                page.screenshot(path=os.path.expanduser("~/Desktop/gm-no-input.png"))
                log("错误截图: ~/Desktop/gm-no-input.png")
                browser.close()
                return {"ok": False, "error": "找不到输入框"}

            log(f"输入框: {input_sel}")

            # ── Layer 3: 人格化输入 ──
            el = page.locator(input_sel).first
            try:
                el.click(timeout=5000)
            except Exception:
                page.evaluate(f"document.querySelector('{input_sel}')?.focus()")
            _human_delay(persona, 0.3, 0.7)

            # Gemini 的 contenteditable 输入框用 fill() 可能不触发 React onChange
            # 改用 type() 逐字输入（同豆包教训）
            page.keyboard.press("Control+a")
            time.sleep(0.1)
            page.keyboard.press("Delete")
            time.sleep(0.1)
            page.keyboard.type(query, delay=random.randint(20, 60))
            _human_delay(persona, 0.5, 1.2)

            # ── 发送（先聚焦，再 Enter——按钮选择器太宽泛可能误触）──
            page.evaluate("document.querySelector('[contenteditable=\"true\"], [role=\"textbox\"]')?.focus()")
            time.sleep(0.3)
            page.keyboard.press("Enter")
            log(f"已发送 (Enter): {query[:60]}")

            # ── 等待回答 ──
            log("等待 Gemini 回答...")
            answer = ""
            prev = ""
            stable = 0
            start = time.time()
            elapsed = 0.0

            while time.time() - start < TIMEOUT / 1000:
                time.sleep(2)
                elapsed = time.time() - start

                text = _extract_answer(page)
                still_gen = _is_generating(page)

                if not text or len(text) < 20:
                    if int(elapsed) % 10 == 0:
                        log(f"等待回答... {elapsed:.0f}s")
                    continue

                # 太短的文本可能是加载中，不判定稳定
                if len(text) < 80 and still_gen:
                    prev = text
                    if int(elapsed) % 10 == 0:
                        log(f"生成中... {elapsed:.0f}s [{len(text)}字]")
                    continue

                if not still_gen and text == prev:
                    stable += 1
                    if stable >= 2 and len(text) > 30:
                        answer = text
                        log(f"ok ({len(answer)}字, {elapsed:.0f}s)")
                        break
                else:
                    stable = 0
                    prev = text

                if int(elapsed) % 10 == 0:
                    log(f"{'生成中' if still_gen else '稳定中'}... {elapsed:.0f}s [{len(text)}字]")

        except Exception as e:
            try:
                page.screenshot(path=os.path.expanduser("~/Desktop/gm-error.png"))
                log("错误截图: ~/Desktop/gm-error.png")
            except Exception:
                pass
            browser.close()
            log(f"Gemini 异常 ({e}), 降级到 DeepSeek...")
            return _fallback_deepseek(query)

        browser.close()

    # 超时强制提取
    if not answer and prev:
        answer = prev
        log(f"超时强制提取 ({len(answer)}字)")

    if not answer:
        log("Gemini 未提取到回答，降级到 DeepSeek...")
        return _fallback_deepseek(query)

    answer = _clean_answer(answer)
    log(f"ok ({elapsed:.0f}s, {len(answer)}字)")

    if raw:
        print(answer)
    return {"ok": True, "answer": answer, "model": "gemini"}


SAVE_FLAG = os.path.join(os.path.expanduser("~"), ".claude", ".gemini-save-now")


def save_state() -> None:
    """首次运行：打开浏览器让用户手动登录，完成后告诉我一声就保存"""
    import atexit

    # 清旧标记
    for p in [SAVE_FLAG]:
        try:
            os.remove(p)
        except FileNotFoundError:
            pass

    from playwright.sync_api import sync_playwright
    log("=" * 50)
    log("打开 Gemini，请在浏览器中手动登录 Google 账号")
    log("登录 + 2FA + 同意条款后，对我说「好了」")
    log("我会立即保存 Cookie，不用等倒计时")
    log("超时保护: 10 分钟自动保存")
    log("=" * 50)

    def _cleanup():
        try:
            os.remove(SAVE_FLAG)
        except FileNotFoundError:
            pass
    atexit.register(_cleanup)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False,
            args=['--disable-blink-features=AutomationControlled', '--no-sandbox'],
        )
        ctx = browser.new_context(
            locale="zh-CN",
            viewport={"width": 1440, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
        )
        page = ctx.new_page()
        page.add_init_script(STEALTH_SCRIPT)
        page.goto(GEMINI_URL, timeout=60000)
        for _ in range(120):  # 10分钟 ÷ 5秒 = 120 次
            if os.path.exists(SAVE_FLAG):
                log("收到信号，立即保存...")
                break
            time.sleep(5)
        else:
            log("超时，自动保存...")
        ctx.storage_state(path=STATE_FILE)
        log(f"Cookie 已保存: {STATE_FILE}")
        browser.close()
        _cleanup()


def _build_parser() -> ArgumentParser:
    parser = ArgumentParser(description="Gemini Web 搜索")
    parser.add_argument("query", nargs="?")
    parser.add_argument("-r", "--raw", action="store_true")
    parser.add_argument("-j", "--json", action="store_true")
    parser.add_argument("--no-headless", action="store_true")
    parser.add_argument("--save-state", action="store_true", help="首次登录保存 Cookie")
    return parser


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    if args.save_state:
        save_state()
        return

    query = args.query
    if not query:
        if not sys.stdin.isatty():
            query = sys.stdin.read().strip()
        else:
            parser.print_usage()
            return

    result = search(query, headless=not args.no_headless)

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
