"""
豆包 Web 搜索 — Playwright 控 www.doubao.com 真实搜索
接口兼容 deepseek_search.search() → 管线直接替换

已知 DOM 特征：
- 真正的输入框是 [contenteditable="plaintext-only"] 或 [contenteditable="true"]
- 有一个隐藏的 <textarea aria-hidden="true">（无障碍 fallback，不可填）
- 回答在 [class*="message"] 流中，最后一条是 AI 回复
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

# 反检测 base 复用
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
DOUBAO_URL = "https://www.doubao.com/chat/"
TIMEOUT = 180_000  # 毫秒（3 分钟）
STATE_FILE = os.path.join(os.path.expanduser("~"), ".claude", "doubao-state.json")

# 反检测脚本
STEALTH_SCRIPT = """\
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh', 'en']});
Object.defineProperty(navigator, 'hardwareConcurrency', {get: () => 8});
Object.defineProperty(navigator, 'deviceMemory', {get: () => 8});
window.chrome = { runtime: {} };
"""

# 输入框选择器（豆包用 Semi Design — semi-input-textarea）
INPUT_SELECTORS = [
    'textarea.semi-input-textarea',
    'div.semi-input-textarea-wrapper textarea',
    '#input-engine-container textarea',
    'textarea[data-sharkid]',
    'textarea:not([aria-hidden="true"])',
    'div.semi-input-textarea-wrapper [contenteditable]',
    '[contenteditable]',
]

# 发送按钮 / 发送方式
SEND_WITH_ENTER = True  # 豆包默认 Enter 发送

# 生成中标志（豆包常见的加载指示器）
GEN_INDICATORS = [
    'button[class*="stop"]',
    'button[aria-label*="Stop"]',
    'button[aria-label*="停止"]',
    '[class*="stop"]',
    # 豆包特有：回答中的光标闪烁
    '[class*="cursor"]',
    # 流式生成中特有的类
    '[class*="generating"]',
]

# 验证码关键词
CAPTCHA_KEYWORDS = [
    "unusual traffic", "verify", "captcha", "不是机器人",
    "I'm not a robot", "reCAPTCHA", "安全检查",
]

# 关掉弹窗的按钮文案
DISMISS_TEXTS = [
    "我知道了", "关闭", "稍后再说", "跳过", "确定",
    "好的", "知道了", "Got it", "I agree", "Accept all",
]

# 新对话按钮文案
NEW_CHAT_TEXTS = [
    "新对话", "新建对话", "New Chat", "清空", "开始新对话",
]


def _fallback_deepseek(query: str) -> dict:
    """豆包不可用时降级到 DeepSeek"""
    try:
        from deepseek_search import search as ds_search_fn
        log("降级: 调用 DeepSeek 搜索...")
        return ds_search_fn(query)
    except ImportError:
        return {"ok": False, "error": "豆包不可用 + DeepSeek 不可用"}


def log(msg: str) -> None:
    """日志，输出到 stderr"""
    print(f"[db-web] {msg}", file=sys.stderr)


def _human_delay(persona, a: Optional[float] = None, b: Optional[float] = None) -> None:
    """人格化的随机延迟"""
    if persona.delay_profile == "gamma":
        wait = random.gammavariate(1.5, 0.5)
    elif persona.delay_profile == "exponential":
        wait = random.expovariate(1.0) + 0.3
    else:
        wait = random.uniform(a or 0.3, b or 1.2)
    time.sleep(max(0.1, min(wait, 5.0)))


def _extract_answer(page) -> str:
    """从豆包页面提取 AI 回答文本
    优先最新 DOM 结构，兜底多种选择器
    """
    return page.evaluate("""() => {
        // 多种容器选择器兜底
        const containers = [
            document.querySelectorAll('div[data-message-id]'),
            document.querySelectorAll('[class*="message"]'),
            document.querySelectorAll('[class*="chat-item"]'),
            document.querySelectorAll('[class*="conversation-item"]'),
        ];
        const sel = [];
        // 找所有可能的消息容器
        for (const nodes of containers) {
            if (nodes && nodes.length) {
                for (const n of nodes) sel.push(n);
            }
        }
        // 找不到容器 → 扫全文
        if (sel.length === 0) {
            const body = document.body?.innerText || '';
            // 去掉"搜索… Ctrl K"这类 UI 噪音
            return body.replace(/搜索\\s*…|Ctrl\\s*K|新对话/gi, '').trim();
        }

        // 从后往前, 取最后一条 AI 回答中内容最长的
        let best = '';
        const seen = new Set();
        for (let i = sel.length - 1; i >= 0; i--) {
            // 多种文本提取路径
            let text = '';
            const el = sel[i];
            // 尝试 contentEditable / 纯文本
            if (el.getAttribute && el.getAttribute('contenteditable')) continue;
            // 尝试已知类名（可能已更新）
            const textEl = el.querySelector(
                '.container-enLQFx, [class*="container"], [class*="content"], [class*="text"], .message-content, [class*="answer"]'
            );
            if (textEl) {
                text = textEl.innerText?.trim() || '';
            }
            if (!text) {
                // 兜底：取容器自己的文本
                const clone = el.cloneNode(true);
                const buttons = clone.querySelectorAll('button, svg, [class*="action"], [class*="toolbar"]');
                for (const b of buttons) b.remove();
                text = clone.innerText?.trim() || '';
            }
            if (!text) continue;
            // 去重（同一个消息被多个选择器命中）
            const key = text.slice(0, 50);
            if (seen.has(key)) continue;
            seen.add(key);
            if (text.length > best.length) {
                best = text;
            }
        }
        return best.substring(0, 10000);  // 限制长度防 OOM
    }""") or ""


def _is_generating(page) -> bool:
    """检测豆包是否仍在生成——看有没有 data-streaming="true" 的消息"""
    try:
        still = page.evaluate("""() => {
            // 有还在流式输出的消息
            const streaming = document.querySelector('[data-streaming="true"]');
            if (streaming) return true;
            // 有停止按钮
            const stopBtn = document.querySelector(
                'button[class*="stop"], button[aria-label*="停止"], button[aria-label*="Stop"]'
            );
            if (stopBtn) return true;
            return false;
        }""")
        return bool(still)
    except Exception:
        pass
    return False


def _is_generating(page) -> bool:
    """检测豆包是否仍在生成"""
    try:
        # 找停止按钮
        for s in ['button[class*="stop"]', 'button[aria-label*="停止"]', 'button[aria-label*="Stop"]']:
            try:
                if page.locator(s).first.is_visible(timeout=200):
                    return True
            except Exception:
                pass
        return False
    except Exception:
        pass
    return False


def _is_logged_in(page) -> bool:
    """检测是否已登录豆包"""
    return page.evaluate("""() => {
        const text = document.body?.innerText || '';
        // 未登录标志
        if (text.includes('登录') && (text.includes('手机') || text.includes('注册') || text.includes('密码'))) {
            return false;
        }
        // 已登录：有输入框
        const input = document.querySelector(
            '[contenteditable="plaintext-only"], [contenteditable="true"], textarea:not([aria-hidden="true"])'
        );
        if (input) return true;
        // 有聊天界面
        if (document.querySelector('[class*="chat"], [class*="conversation"], [class*="dialog"]')) return true;
        return false;
    }""")


def _has_captcha(page) -> bool:
    """验证码检测"""
    html = page.evaluate("() => document.body?.innerText || ''")
    return any(kw.lower() in html.lower() for kw in CAPTCHA_KEYWORDS)


def _dismiss_popups(page) -> None:
    """关弹窗"""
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
    """清理回答 UI 噪音"""
    # 去掉常见 UI 元素
    text = re.sub(r'复制|点赞|踩|分享|举报|停止生成|重新回答|编辑', '', text)
    # 去掉侧边栏/导航关键词行
    text = re.sub(r'^.*?(?:豆包|新对话|Ctrl K|问候|新办公任务).*?$', '', text, flags=re.MULTILINE)
    # 去掉 "AI 生成可能有误 请核实" 类免责行
    text = re.sub(r'^.*?AI 生成.*?(?:有误|核实).*?$', '', text, flags=re.MULTILINE)
    # 去掉快速建议区域（"快速\n新\n..." 模式）
    text = re.sub(r'\n(?:快速|新)\n(?:PPT|图像|视频|翻译|更多).*$', '', text, flags=re.DOTALL)
    # 去掉用户问题回声（紧挨着 AI 回答前面那段用户问的）
    text = re.sub(r'^.*?\n\n', '', text, count=1)  # 去掉第一段（通常是用户/Echo）
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def _new_conversation(page) -> None:
    """尝试清空/新建对话（避免上次会话残留干扰）"""
    for txt in NEW_CHAT_TEXTS:
        try:
            btn = page.locator(f'button:has-text("{txt}"), span:has-text("{txt}"), a:has-text("{txt}")').first
            if btn.count() > 0 and btn.is_visible(timeout=500):
                btn.click()
                log(f"新对话: {txt}")
                time.sleep(2)
                return
        except Exception:
            pass


def _find_input(page) -> Optional[str]:
    """定位输入框选择器 — 优先 contenteditable"""
    for s in INPUT_SELECTORS:
        try:
            els = page.locator(s)
            count = els.count()
            if count > 0:
                # 验证至少有一个可见
                for i in range(min(count, 3)):
                    try:
                        if els.nth(i).is_visible():
                            return s
                    except Exception:
                        pass
        except Exception:
            pass
    # 兜底：扫描所有 contenteditable
    try:
        ce = page.locator('[contenteditable]')
        if ce.count() > 0:
            return '[contenteditable]'
    except Exception:
        pass
    return None


def search(query: str, headless: bool = True, raw: bool = False, debug: bool = False) -> dict:
    """豆包搜索主入口

    Args:
        query: 搜索问题
        headless: 是否无头模式
        raw: 是否直接打印结果
        debug: 失败时保存截图+HTML

    Returns:
        {"ok": True, "answer": str, "model": "doubao"} 或
        {"ok": False, "error": str}
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"ok": False, "error": "pip install playwright"}

    if not os.path.exists(STATE_FILE):
        log("未找到登录态 Cookie，降级到 DeepSeek...")
        log("提示: 先运行 python doubao_search.py --save-state 手动登录")
        return _fallback_deepseek(query)

    persona = SessionPersona()
    log(f"人格: {persona.name} viewport={persona.viewport}")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=headless,
            args=[
                '--disable-blink-features=AutomationControlled',
                '--no-sandbox',
                '--disable-features=IsolateOrigins,site-per-process',
                '--window-size=1440,900',
            ] + (['--headless=new'] if headless else []),
        )

        ctx = browser.new_context(
            locale="zh-CN",
            viewport={"width": 1440, "height": 900},  # 强制大桌面视口
            storage_state=STATE_FILE,
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
        )
        log("已加载登录态 Cookie")

        page = ctx.new_page()
        page.add_init_script(STEALTH_SCRIPT)
        w, h = persona.viewport
        page.set_viewport_size({"width": w, "height": h})

        try:
            log("打开豆包...")
            page.goto(DOUBAO_URL, timeout=60000)
            try:
                page.wait_for_load_state("networkidle", timeout=20000)
            except Exception:
                pass
            _human_delay(persona, 3, 6)

            if _has_captcha(page):
                log("验证码拦截，降级到 DeepSeek...")
                browser.close()
                return _fallback_deepseek(query)

            if not _is_logged_in(page):
                log("Cookie 过期，重新登录...")
                browser.close()
                return _fallback_deepseek(query)

            _dismiss_popups(page)

            # ── 找输入框（不点新对话——避免页面重载搞丢输入框）──
            input_sel = _find_input(page)
            if not input_sel:
                try:
                    page.screenshot(path=os.path.expanduser("~/Desktop/db-no-input.png"))
                    log("截图: ~/Desktop/db-no-input.png")
                except Exception:
                    pass
                browser.close()
                return {"ok": False, "error": "找不到输入框"}

            log(f"输入框: {input_sel}")

            # ── 检查遮罩/引导层 ──
            _dismiss_popups(page)
            time.sleep(2)
            # 专门关掉可能存在的引导遮罩
            page.evaluate("""() => {
                // 找所有可能的模态遮罩并关闭
                document.querySelectorAll('[class*="modal"], [class*="overlay"], [class*="mask"], [class*="dialog"]').forEach(el => {
                    if (el.offsetParent !== null) {
                        const closeBtn = el.querySelector('button[class*="close"], button[aria-label*="关闭"], svg[class*="close"]');
                        if (closeBtn) closeBtn.click();
                    }
                });
            }""")
            time.sleep(1)

            # ── 聚焦 + 输入 ──
            # 豆包 textarea 在 Semi Design 里被 overlay 挡住，click 无效
            # 统一用 JS focus + keyboard 输入
            # 前缀"请用文字回答"会触发AI先回"好的你直接说"(~36字)，但它是前言不是答案
            # 策略：保留前缀让AI切换到文字模式，但稳定性检测会跳过简短前言
            text_query = "请用文字回答：\n" + query
            page.evaluate("document.querySelector('textarea.semi-input-textarea')?.focus()")
            time.sleep(0.5)
            # Ctrl+A 清空
            page.keyboard.press("Control+a")
            time.sleep(0.2)
            page.keyboard.press("Delete")
            time.sleep(0.1)
            # type() 逐字输入触发 React onChange
            page.keyboard.type(text_query, delay=random.randint(30, 80))
            _human_delay(persona, 0.5, 1.2)

            # ── 发送（纯键盘 Enter，比按钮更可靠）──
            # 先聚焦输入框确认
            page.evaluate("document.querySelector('textarea.semi-input-textarea')?.focus()")
            time.sleep(0.3)
            page.keyboard.press("Enter")
            log(f"已发送 (Enter): {query[:80]}")

            # ── 等发送确认 + 检测验证码 ──
            time.sleep(3)
            if _has_captcha(page):
                log("检测到验证码，降级到 DeepSeek...")
                browser.close()
                return _fallback_deepseek(query)

            # ── 先尝试直接提取（可能已经渲染出来了）──
            log("等待 AI 回答...")
            answer = ""
            prev_ans = ""
            stable = 0
            start = time.time()
            directly_extracted = False

            PREAMBLE_KEYWORDS = [
                "你直接把需要解答的问题", "请上传", "发给我", "你说得对",
                "请直接告诉我", "可以开始", "请提出", "请告诉我",
            ]

            def _is_preamble(text: str) -> bool:
                """检测是否只是前言而非真正答案（AI对"请用文字回答"的回应）"""
                if len(text) < 80:
                    return True  # 太短不可能是答案
                t = text.lower()
                for kw in PREAMBLE_KEYWORDS:
                    if kw.lower() in t:
                        return True
                return False

            while time.time() - start < 60:
                time.sleep(3)
                elapsed = time.time() - start

                text = _extract_answer(page)
                if not text:
                    continue

                if text == prev_ans:
                    # 两次相同 → 可能生成完了
                    if _is_preamble(text):
                        # 前言，不是真答案，继续等
                        log(f"前言 ({len(text)}字), 继续等待...")
                        stable = 0
                        prev_ans = ""
                        continue
                    stable += 1
                else:
                    stable = 0
                    prev_ans = text

                if stable >= 2 and not _is_preamble(text):
                    answer = text
                    directly_extracted = True
                    log(f"已提取 ({len(answer)}字, {elapsed:.0f}s)")
                    break

                if int(elapsed) % 15 == 0:
                    log(f"等待回答... {elapsed:.0f}s (当前{len(text)}字)")

            # ── 直接提取失败 → 刷新页面，从历史对话中取 ──
            if not directly_extracted:
                log("直接提取不可用")

                # debug: 截图+保存 HTML
                if debug:
                    try:
                        import datetime as dt
                        ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
                        page.screenshot(path=os.path.expanduser(f"~/Desktop/db-debug-{ts}.png"))
                        html = page.evaluate("() => document.body?.innerHTML?.substring(0, 50000) || ''")
                        with open(os.path.expanduser(f"~/Desktop/db-debug-{ts}.html"), "w", encoding="utf-8") as f:
                            f.write(html)
                        log(f"debug: ~/Desktop/db-debug-{ts}.png + .html")
                    except Exception as e:
                        log(f"debug save failed: {e}")

                log("刷新页面获取...")
                time.sleep(3)
                page.reload()
                try:
                    page.wait_for_load_state("networkidle", timeout=20000)
                except Exception:
                    pass
                time.sleep(4)
                _dismiss_popups(page)

                # 点开最新对话
                log("查找最新对话...")
                for _ in range(20):  # 最多等 40s
                    time.sleep(2)
                    elapsed = time.time() - start

                    # 先看对话消息直接出现了没有
                    text = _extract_answer(page)
                    if text and len(text) > 100 and not _is_preamble(text):
                        # 找到了！不用点
                        if text == prev_ans:
                            stable += 1
                            if stable >= 2:
                                answer = text
                                break
                        else:
                            stable = 0
                            prev_ans = text
                        continue

                    # 没找到消息 → 在侧边栏找最新的非搜索对话
                    clicked = page.evaluate("""() => {
                        const items = document.querySelectorAll(
                            '[class*="chat"], [class*="history"], [class*="session"], [class*="conversation"], aside a, nav a'
                        );
                        let best = null, bestLen = 999;
                        for (const el of items) {
                            const t = (el.innerText || '').trim();
                            const r = el.getBoundingClientRect();
                            if (r.width < 40 || r.height < 20) continue;
                            if (!t || t.length < 3 || t.length > 25) continue;
                            if (['云盘','本地电脑','技能','登录','新对话','Ctrl','搜索','K'].some(x => t.includes(x))) continue;
                            if (t.length < bestLen) { best = el; bestLen = t.length; }
                        }
                        if (best) { best.click(); return best.innerText?.trim() || ''; }
                        return '';
                    }""")
                    if clicked:
                        log(f"点击对话: {clicked[:30]}")
                        time.sleep(3)
                    else:
                        if elapsed > 30 and int(elapsed) % 10 < 2:
                            log(f"等待对话列表... {elapsed:.0f}s")

                if not answer and prev_ans and not _is_preamble(prev_ans):
                    answer = prev_ans

        except Exception as e:
            if debug:
                try:
                    import datetime as dt; ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
                    page.screenshot(path=os.path.expanduser(f"~/Desktop/db-crash-{ts}.png"))
                    log(f"crash screenshot: ~/Desktop/db-crash-{ts}.png")
                except: pass
            try:
                page.screenshot(path=os.path.expanduser("~/Desktop/db-error.png"))
                log("截图: ~/Desktop/db-error.png")
            except Exception:
                pass
            browser.close()
            log(f"异常 ({e}), 降级到 DeepSeek...")
            return _fallback_deepseek(query)

        browser.close()

    if not answer:
        log("豆包未提取到回答，降级到 DeepSeek...")
        return _fallback_deepseek(query)

    answer = _clean_answer(answer)
    log(f"ok ({elapsed:.0f}s, {len(answer)}字)")

    if raw:
        print(answer)
    return {"ok": True, "answer": answer, "model": "doubao"}


SAVE_FLAG = os.path.join(os.path.expanduser("~"), ".claude", ".doubao-save-now")


def save_state() -> None:
    """首次登录 / 重保存 Cookie"""
    import atexit

    for p in [SAVE_FLAG]:
        try:
            os.remove(p)
        except FileNotFoundError:
            pass

    from playwright.sync_api import sync_playwright
    log("=" * 50)
    log("打开豆包，请在浏览器中手动登录")
    log("登录后，对我说「好了」")
    log("我会立即保存 Cookie")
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
        page.goto(DOUBAO_URL, timeout=60000)
        for _ in range(120):
            if os.path.exists(SAVE_FLAG):
                log("收到信号，立即保存...")
                break
            time.sleep(5)
        else:
            log("超时，自动保存...")
        ctx.storage_state(path=STATE_FILE)
        log(f"Cookie 已保存: {STATE_FILE} ({os.path.getsize(STATE_FILE)} bytes)")
        browser.close()
        _cleanup()


def _build_parser() -> ArgumentParser:
    parser = ArgumentParser(description="豆包 Web 搜索")
    parser.add_argument("query", nargs="?")
    parser.add_argument("-r", "--raw", action="store_true")
    parser.add_argument("-j", "--json", action="store_true")
    parser.add_argument("--no-headless", action="store_true")
    parser.add_argument("--debug", action="store_true", help="失败时保存截图+HTML到桌面")
    parser.add_argument("--save-state", action="store_true", help="登录保存 Cookie")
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
            sys.exit(1)

    result = search(query, headless=not args.no_headless, raw=args.raw, debug=args.debug)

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
            sys.exit(1)


if __name__ == "__main__":
    main()
