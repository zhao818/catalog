"""
GPT (ChatGPT) Web 搜索 — Playwright 控 chatgpt.com + 反检测三层
接口兼容 deepseek_search.search() → 管线直接替换

两种模式：
  默认(chromium + 代理)：适合有可用系统代理的环境，用 --save-cookies 注入 Cookie
  --edge：直接驱动本机 Edge 浏览器（复用里面已装的 Hoxx 扩展 + 已登录的 ChatGPT）
          chatgpt.com 只有走 Hoxx 才能通，且 Hoxx 要验证码，所以必须用真实 Edge

Cookie 来源：浏览器导出 JSON → --save-cookies 转成 Playwright storage_state
"""
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from argparse import ArgumentParser
from typing import Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

_BLOG_SCRIPTS = os.path.join("H:", "world-corner-blog", "scripts")
if os.path.isdir(_BLOG_SCRIPTS) and _BLOG_SCRIPTS not in sys.path:
    sys.path.insert(0, _BLOG_SCRIPTS)

try:
    from platforms.base import (
        SessionPersona,
        _gamma_delay,
        _normal_delay,
        _exp_delay,
    )
except ImportError:
    class SessionPersona:
        name = "normal"
        viewport = (1440, 900)
        config = {"delay_profile": "normal", "typing_speed": (20, 60),
                  "error_rate": 0.02, "fidget_prob": 0.2,
                  "scroll_pause": (0.5, 1.5), "click_offset": (0.2, 0.8)}

    def _gamma_delay(b): return random.gammavariate(2.0, b / 2.0) / 1000.0
    def _exp_delay(b): return random.expovariate(1.0 / (b / 1000.0))
    def _normal_delay(b): return random.uniform(b * 0.5, b * 1.5) / 1000.0


class _FallbackSignal(Exception):
    """触发降级到 DeepSeek"""


# ── 常量 ──
GPT_URL = "https://chatgpt.com/"
TIMEOUT = 300_000  # 毫秒（5分钟）
STATE_FILE = os.path.join(os.path.expanduser("~"), ".claude", "gpt-state.json")
EDGE_PROFILE_SRC = os.path.join(
    os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Edge", "User Data"
)
EDGE_DEBUG_PORT = 9222
EDGE_EXE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def _edge_exe() -> str:
    for c in EDGE_EXE_CANDIDATES:
        if os.path.exists(c):
            return c
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                             r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe") as k:
            return winreg.QueryValue(k, "")
    except Exception:
        pass
    return EDGE_EXE_CANDIDATES[0]

# 反检测脚本（OpenAI 反爬较强）
STEALTH_SCRIPT = """\
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh', 'en']});
Object.defineProperty(navigator, 'hardwareConcurrency', {get: () => 8});
Object.defineProperty(navigator, 'deviceMemory', {get: () => 8});
window.chrome = { runtime: {} };
const origQuery = Permissions.prototype.query;
Permissions.prototype.query = function(desc) {
    if (desc.name === 'notifications') return Promise.resolve({state: 'prompt'});
    return origQuery.call(this, desc);
};
"""

INPUT_SELECTORS = [
    'div#prompt-textarea[contenteditable]',
    '#prompt-textarea',
    'textarea[data-id="root"]',
    'textarea[placeholder*="Message"]',
    'textarea[placeholder*="Send"]',
    '[contenteditable="true"]',
    'div[contenteditable="plaintext-only"]',
    '[role="textbox"]',
]

SEND_SELECTORS = [
    'button[data-testid="send-button"]',
    'button[aria-label*="Send"]',
    'button[aria-label*="发送"]',
    'button[data-testid="composer-send-button"]',
]

STOP_SELECTORS = [
    'button[data-testid="stop-button"]',
    'button[aria-label*="Stop"]',
    'button[aria-label*="停止"]',
]

CAPTCHA_KEYWORDS = [
    "unusual traffic", "verify", "captcha", "不是机器人",
    "I'm not a robot", "reCAPTCHA", "安全检查",
    "Access denied", "just a moment",
]

DISMISS_TEXTS = ["Got it", "I agree", "Accept all", "关闭", "确定", "稍后再说", "跳过"]


def _fallback_deepseek(query: str) -> dict:
    """GPT 不可用时降级到 DeepSeek（独立子进程，避免模块/环境互相污染）"""
    import subprocess
    log("降级: 调用 DeepSeek 搜索...")
    here = os.path.dirname(os.path.abspath(__file__))
    ds = os.path.join(here, "deepseek_search.py")
    try:
        proc = subprocess.run(
            [sys.executable, ds, query, "-j"],
            capture_output=True, text=True, timeout=600,
        )
        txt = proc.stdout.strip()
        if not txt:
            return {"ok": False, "error": f"DeepSeek 无输出: {proc.stderr[-300:]}"}
        try:
            return json.loads(txt)
        except Exception:
            return {"ok": False, "error": f"DeepSeek 输出解析失败: {txt[-300:]}"}
    except Exception as e:
        return {"ok": False, "error": f"DeepSeek 降级失败: {e}"}


def log(msg: str) -> None:
    print(f"[gpt-web] {msg}", file=sys.stderr)


def _proxy_server() -> Optional[str]:
    """读取系统代理（chromium 模式用）"""
    for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        v = os.environ.get(k)
        if v:
            return v
    return None


def _human_delay(persona, base_ms: float = 600) -> None:
    """Layer 2：人性化延时（按人格选 gamma/normal/exponential 分布）"""
    profile = getattr(persona, "config", {}).get("delay_profile", "normal")
    if profile == "gamma":
        time.sleep(min(_gamma_delay(base_ms), 5.0))
    elif profile == "exponential":
        time.sleep(min(_exp_delay(base_ms), 6.0))
    else:
        time.sleep(min(_normal_delay(base_ms), 5.0))


def _apply_stealth(page) -> None:
    """Layer 1：统一隐身 —— playwright-stealth 覆盖全部指纹 + 手动关键覆盖兜底"""
    # 先跑 playwright-stealth（最完整）
    try:
        from playwright_stealth import Stealth
        Stealth().apply_stealth_sync(page)
    except Exception:
        pass
    # 再叠加手动关键覆盖（防止 stealth 漏项，尤其是 webdriver/webgl）
    page.add_init_script(STEALTH_SCRIPT)


def _random_ua() -> str:
    """随机桌面 UA（Chrome 120-131），配合随机视口降低指纹一致性"""
    ver = random.randint(120, 131)
    return (
        f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        f"AppleWebKit/537.36 (KHTML, like Gecko) "
        f"Chrome/{ver}.0.0.0 Safari/537.36"
    )


def _human_type(page, selector: str, text: str, persona) -> None:
    """Layer 2：人性化打字 —— 先真实鼠标点击放置光标（ProseMirror 必须），再逐字输入

    人格速度 + 随机打错 + 回删 + 长词前停顿
    """
    cfg = getattr(persona, "config", {})
    delay_range = cfg.get("typing_speed", (20, 60))
    error_rate = cfg.get("error_rate", 0.02)
    # 真实鼠标点击放置光标（避开同 id 隐藏 textarea，且 ProseMirror 需要真实点击）
    if not _human_click(page, selector, persona):
        page.evaluate(f"document.querySelector('{selector}')?.focus()")
    time.sleep(0.3)
    page.keyboard.press("Control+a"); time.sleep(0.1)
    page.keyboard.press("Delete"); time.sleep(0.15)
    for ch in text:
        if random.random() < error_rate:
            wrong = chr((ord(ch) + random.randint(-2, 2)) % 0x10000)
            page.keyboard.type(wrong, delay=random.randint(*delay_range))
            time.sleep(random.uniform(0.1, 0.3))
            page.keyboard.press("Backspace")
            time.sleep(random.uniform(0.05, 0.15))
        page.keyboard.type(ch, delay=random.randint(*delay_range))
        if len(text) > 12 and random.random() < 0.04:
            time.sleep(random.uniform(0.2, 0.6))  # 长词前偶发停顿
    # 偶发犹豫：多打一个字再删
    if random.random() < cfg.get("fidget_prob", 0.2):
        time.sleep(random.uniform(0.3, 0.9))
        page.keyboard.type("。", delay=random.randint(*delay_range))
        time.sleep(0.2)
        page.keyboard.press("Backspace")


def _human_click(page, selector: str, persona) -> bool:
    """Layer 2：非中心点击（偏移 20%-80%）+ 变速等待，更像真人"""
    try:
        el = page.locator(selector).first
        box = el.bounding_box(timeout=3000)
        if not box:
            el.click(timeout=3000)
            return True
        cfg = getattr(persona, "config", {})
        off = cfg.get("click_offset", (0.2, 0.8))
        x = box["x"] + box["width"] * random.uniform(*off)
        y = box["y"] + box["height"] * random.uniform(*off)
        page.mouse.click(x, y)
        return True
    except Exception:
        return False


def _random_fidget(page, persona) -> None:
    """Layer 2：人格决定概率的犹豫动作（微滚/停顿/回滚）"""
    cfg = getattr(persona, "config", {})
    if random.random() >= cfg.get("fidget_prob", 0.2):
        return
    kind = random.random()
    if kind < 0.4:
        page.mouse.wheel(0, random.randint(-60, 120))
    elif kind < 0.7:
        time.sleep(random.uniform(0.4, 1.2))
    else:
        page.mouse.wheel(0, random.randint(-40, -10))
        time.sleep(0.3)
        page.mouse.wheel(0, random.randint(10, 60))


def _detect_chatgpt_profile(override: Optional[str] = None) -> str:
    """定位含 Hoxx VPN + ChatGPT 登录的 Edge profile"""
    if override:
        return override
    if not os.path.isdir(EDGE_PROFILE_SRC):
        raise RuntimeError("找不到 Edge User Data 目录")

    HOXX_ID = "mmkgibaofkehmmnbcfleonelhenlgcbc"

    scored = []

    def _has_ext(pname, ext_id):
        d = os.path.join(EDGE_PROFILE_SRC, pname, "Extensions", ext_id)
        return os.path.isdir(d)

    for name in os.listdir(EDGE_PROFILE_SRC):
        d = os.path.join(EDGE_PROFILE_SRC, name)
        if not os.path.isdir(d):
            continue
        # 对不重要的系统级目录直接跳过
        if name.startswith(("Edge ", "GPUCache", "ShaderCache", "GrShaderCache",
                           "MEIPreload", "component", "Safe Browsing",
                           "OnDeviceHead", "Subresource", "Certificate",
                           "TrustToken", "Optimization", "hyphen",
                           "OriginTrials", "Site", "Provenance", "FirstParty",
                           "SmartScreen", "CrowdDeny", "PKIMetadata")):
            continue
        score = 0
        # 有 Hoxx 扩展 → 最高分
        if _has_ext(name, HOXX_ID):
            score += 100
        if os.path.isdir(os.path.join(d, "Extensions")):
            score += 10
        # 有 chatgpt cookie
        ck = os.path.join(d, "Network", "Cookies")
        if os.path.exists(ck):
            score += 1
            try:
                import sqlite3
                con = sqlite3.connect(f"file:{ck}?immutable=1", uri=True)
                hosts = set(r[0] for r in con.execute(
                    "SELECT host_key FROM cookies").fetchall())
                con.close()
                if any("chatgpt.com" in h or "openai.com" in h for h in hosts):
                    score += 50
            except Exception:
                pass
        scored.append((score, name))

    scored.sort(reverse=True)
    if scored and scored[0][0] > 0:
        log(f"检测到 Hoxx/ChatGPT profile: {scored[0][1]} (score={scored[0][0]})")
        return scored[0][1]
    return "Profile 2" if os.path.isdir(os.path.join(EDGE_PROFILE_SRC, "Profile 2")) else "Default"


def _launch_or_connect_edge(p):
    """启动 Edge（含 Hoxx VPN）—— 固定 profile + --load-extension

    用固定临时目录（非随机），Hoxx 的登录态/连接状态会在目录中持久化，
    首次需要手动连接，之后启动 Hoxx 自动恢复连接。
    """
    hoxx_id = "mmkgibaofkehmmnbcfleonelhenlgcbc"
    hoxx_dir = os.path.join(EDGE_PROFILE_SRC, "Profile 2", "Extensions", hoxx_id)
    try:
        vers = [d for d in os.listdir(hoxx_dir) if os.path.isdir(os.path.join(hoxx_dir, d))]
    except OSError:
        raise RuntimeError(f"Hoxx 扩展目录不可读: {hoxx_dir}")
    if not vers:
        raise RuntimeError(f"找不到 Hoxx 扩展版本: {hoxx_dir}")
    hoxx_path = os.path.join(hoxx_dir, sorted(vers)[-1])
    log(f"Hoxx: {hoxx_path}")

    # 固定临时目录，Hoxx 状态持久化
    prof_dir = os.path.join(tempfile.gettempdir(), "gpt-hoxx-profile")

    log("启动 Edge (固定 profile + --load-extension Hoxx)...")
    ctx = p.chromium.launch_persistent_context(
        user_data_dir=prof_dir,
        channel="msedge",
        headless=False,
        args=[
            f"--disable-extensions-except={hoxx_path}",
            f"--load-extension={hoxx_path}",
            '--disable-blink-features=AutomationControlled',
            '--no-first-run',
            '--no-default-browser-check',
        ],
        viewport={"width": 1440, "height": 900},
        locale="zh-CN",
    )

    for _ in range(10):
        time.sleep(0.5)
        if ctx.pages:
            break
    if not ctx.pages:
        ctx.new_page()
    page = ctx.pages[0]

    # Hoxx 需要几秒初始化，首次等待 10 秒
    log("等待 Hoxx 扩展初始化...")
    time.sleep(10)

    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE) as f:
                state = json.load(f)
            ctx.add_cookies(state.get("cookies", []))
            log(f"已注入 {len(state.get('cookies',[]))} 条 Cookie")
        except Exception as e:
            log(f"Cookie 注入跳过: {e}")

    log("Edge 已启动 — 只有 Hoxx 一个扩展")
    log("请在 [弹出的 Edge 窗口] 中：")
    log("  ① 点击工具栏右上角拼图图标 → 点 Hoxx VPN")
    log("  ② 在弹出的 Hoxx 面板中点 Connect")
    log("  ③ 等图标变绿后脚本会自动检测")
    return ctx, page


def _extract_answer(page) -> str:
    return page.evaluate("""() => {
        // 优先 data-message-author-role 属性找最后一条 AI 回复
        let msgs = document.querySelectorAll('[data-message-author-role="assistant"]');
        if (msgs.length > 0) {
            const last = msgs[msgs.length - 1];
            const clone = last.cloneNode(true);
            clone.querySelectorAll('button, svg, [class*="action"], [class*="toolbar"], [class*="copy"], [class*="voice"]').forEach(b => b.remove());
            const t = clone.innerText?.trim() || '';
            if (t.length > 20) return t;
        }
        // 备用：从对话区域提取最后一条非用户消息
        let conv = document.querySelector('[class*="conversation"], main, [role="region"]');
        if (conv) {
            let all = [...conv.querySelectorAll('[class*="message"], [data-message-author-role]')];
            for (let i = all.length - 1; i >= 0; i--) {
                let role = all[i].getAttribute('data-message-author-role') || '';
                if (role === 'assistant' || (!role && !all[i].querySelector('[class*="user"]'))) {
                    let t = (all[i].innerText || '').trim();
                    if (t.length > 50) return t;
                }
            }
        }
        // 兜底：取页面主体中多行的纯文本
        let body = document.body?.innerText || '';
        let lines = body.split('\\n').filter(l => l.trim().length > 20);
        if (lines.length > 3) return lines.slice(1).join('\\n');
        return '';
    }""") or ""


def _is_generating(page) -> bool:
    try:
        for s in STOP_SELECTORS:
            if page.locator(s).first.is_visible(timeout=200):
                return True
    except Exception:
        pass
    return False


def _has_captcha(page) -> bool:
    html = page.evaluate("() => document.body?.innerText || ''")
    return any(kw.lower() in html.lower() for kw in CAPTCHA_KEYWORDS)


def _is_logged_in(page) -> bool:
    return page.evaluate("""() => {
        const text = document.body?.innerText || '';
        if (text.includes('Log in') && text.includes('ChatGPT')) return false;
        if (text.includes('Sign in') && text.includes('OpenAI')) return false;
        const input = document.querySelector('#prompt-textarea, textarea, [contenteditable="true"]');
        if (input) return true;
        if (document.querySelector('[data-message-author-role]')) return true;
        return false;
    }""")


def _dismiss_popups(page) -> None:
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
    text = re.sub(r'复制|Copy|Share|分享|点赞|踩|编辑|Regenerate|重新生成', '', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def _find_input(page) -> Optional[str]:
    # 优先 ProseMirror 编辑器（避开同 id="prompt-textarea" 的隐藏 fallback textarea）
    preferred = "div#prompt-textarea[contenteditable]"
    try:
        if page.locator(preferred).count() > 0:
            return preferred
    except Exception:
        pass
    for s in INPUT_SELECTORS:
        if s == preferred:
            continue
        try:
            if page.locator(s).count() > 0:
                return s
        except Exception:
            pass
    return None


def _editor_text(page, sel: str) -> str:
    """读取编辑器当前文本，用于输入校验"""
    return page.evaluate(
        f"() => (document.querySelector('{sel}')?.innerText || '').trim()"
    ) or ""


def _find_send(page) -> Optional[str]:
    for s in SEND_SELECTORS:
        try:
            if page.locator(s).count() > 0:
                return s
        except Exception:
            pass
    return None


def search(query: str, headless: bool = True, raw: bool = False,
           debug: bool = False, edge: bool = False) -> dict:
    """GPT 搜索主入口

    Args:
        edge: True 时驱动本机 Edge（Hoxx + 已登录 ChatGPT），此时 headless 强制为 False
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"ok": False, "error": "pip install playwright"}

    persona = SessionPersona()
    log(f"人格: {persona.name} viewport={persona.viewport}")

    need_fallback = False
    fb_reason = ""

    p = sync_playwright().start()
    browser_or_ctx = None
    page = None
    try:
        if edge:
            # ── Edge 模式：临时副本 + launch_persistent_context（含 Hoxx VPN）──
            ctx, page = _launch_or_connect_edge(p)
            log("Edge 模式: 固定 profile + --load-extension Hoxx")
            log("提示: 请在弹出的 Edge 窗口中手动完成 Hoxx 连接，脚本最长等待 5 分钟")
            log("提示: 如果在 Edge 中手动打开 chatgpt.com 能访问，脚本也会自动继续")
            # 等 Hoxx 连通（300s）—— 当前 page 死了就替换，不多开 tab
            hoxx_ok = False
            for i in range(300):
                time.sleep(1)
                # page 死了 → 关掉重建
                try:
                    page.evaluate("1")
                except Exception:
                    try:
                        page.close()
                    except Exception:
                        pass
                    page = ctx.new_page()
                try:
                    resp = page.goto(GPT_URL, timeout=30000)
                    time.sleep(3)
                    body_text = (page.evaluate("() => document.body?.innerText?.slice(0,200) || ''") or '').strip()
                    inp = _find_input(page)
                    if inp or "ChatGPT" in body_text:
                        log(f"检测到 ChatGPT 已就绪 (第{i+1}s)")
                        hoxx_ok = True
                        break
                except Exception as e:
                    err = str(e)[:100]
                    if i % 5 == 0:
                        log(f"等待连接... 第{i+1}s — {err}")
            if not hoxx_ok:
                if debug:
                    try:
                        page.screenshot(path=os.path.expanduser("~/Desktop/gpt-hoxx-fail.png"))
                        log("截图保存: ~/Desktop/gpt-hoxx-fail.png")
                    except Exception:
                        pass
                fb_reason = "Hoxx 未连通或 ChatGPT 不可达 (300s 超时)"
                raise _FallbackSignal()
            # 关闭多余的 tab，只在当前 page 上操作
            for pg in ctx.pages:
                if pg != page:
                    try:
                        p.close()
                    except Exception:
                        pass
        else:
            # ── 常规模式：直连 ChatGPT（需系统代理）──
            launch_args = [
                '--disable-blink-features=AutomationControlled',
                '--no-sandbox',
                '--disable-features=IsolateOrigins,site-per-process',
                '--window-size=1440,900',
            ]
            proxy = _proxy_server()
            lk = {"headless": headless, "args": launch_args}
            if proxy:
                lk["proxy"] = {"server": proxy}
                log(f"使用代理: {proxy}")
            browser = p.chromium.launch(**lk)
            browser_or_ctx = browser
            ctx = browser.new_context(
                locale="zh-CN",
                viewport={"width": persona.viewport[0], "height": persona.viewport[1]},
                user_agent=_random_ua(),
                storage_state=STATE_FILE,
            )
            log("已加载登录态 Cookie")
            page = ctx.new_page()

        # ── Layer 1: 统一隐身（playwright-stealth + 手动兜底）──
        _apply_stealth(page)
        # ── Layer 2/3: 随机视口（人格已带 ±5% 微调）──
        w, h = persona.viewport
        page.set_viewport_size({"width": w, "height": h})
        log(f"反检测: 人格={persona.name} viewport={w}x{h}")

        log("打开 ChatGPT...")
        if not edge:
            page.goto(GPT_URL, timeout=60000)
            try:
                page.wait_for_load_state("networkidle", timeout=20000)
            except Exception:
                pass
        _human_delay(persona, 4000)

        if _has_captcha(page):
            fb_reason = "检测到验证码"
            raise _FallbackSignal()

        if not edge and not _is_logged_in(page):
            fb_reason = "Cookie 过期"
            raise _FallbackSignal()

        _dismiss_popups(page)

        input_sel = _find_input(page)
        if not input_sel:
            if debug:
                page.screenshot(path=os.path.expanduser("~/Desktop/gpt-no-input.png"))
            fb_reason = "找不到输入框"
            raise _FallbackSignal()

        log(f"输入框: {input_sel}")

        page.evaluate("""() => {
            document.querySelectorAll('[class*="modal"], [class*="overlay"], [class*="mask"]').forEach(el => {
                if (el.offsetParent !== null) {
                    const closeBtn = el.querySelector('button[class*="close"], button[aria-label*="关闭"], svg[class*="close"]');
                    if (closeBtn) closeBtn.click();
                }
            });
        }""")
        time.sleep(1)

        # ── 聚焦 + Layer 2 人性化输入 ──
        try:
            page.locator(input_sel).first.click(timeout=5000)
        except Exception:
            page.evaluate(f"document.querySelector('{input_sel}')?.focus()")
        _human_delay(persona, 400)
        _random_fidget(page, persona)

        _human_type(page, input_sel, query, persona)
        # ── 输入校验：确认文字真的进了编辑器，否则重试 ──
        typed = _editor_text(page, input_sel)
        if len(typed) < max(1, int(len(query) * 0.5)):
            log(f"输入校验失败 ({len(typed)}/{len(query)}字)，重试一次...")
            _human_type(page, input_sel, query, persona)
            time.sleep(0.5)
            typed = _editor_text(page, input_sel)
            log(f"重试后编辑器内容: {len(typed)}字")
        else:
            log(f"输入成功 ({len(typed)}字)")
        _human_delay(persona, 800)

        # ── 发送（优先非中心点击发送按钮，否则 Enter）──
        page.evaluate(f"document.querySelector('{input_sel}')?.focus()")
        time.sleep(0.3)
        _random_fidget(page, persona)
        send_sel = _find_send(page)
        if send_sel and _human_click(page, send_sel, persona):
            log(f"已点击发送: {query[:60]}")
        else:
            page.keyboard.press("Enter")
            log(f"已发送 (Enter): {query[:60]}")

        log("等待 GPT 回答...")
        answer = ""
        prev = ""
        stable = 0
        start = time.time()
        elapsed = 0.0
        retried = False  # 是否已刷新重试过一次

        while time.time() - start < TIMEOUT / 1000:
            time.sleep(2)
            elapsed = time.time() - start

            try:
                text = _extract_answer(page)
                still_gen = _is_generating(page)
            except Exception:
                # ChatGPT 页面导航/重渲染导致 context 销毁，稍后重试
                time.sleep(2)
                try:
                    text = _extract_answer(page)
                    still_gen = _is_generating(page)
                except Exception:
                    if int(elapsed) % 10 == 0:
                        log(f"等待回答... {elapsed:.0f}s (重试)")
                    continue

            if not text or len(text) < 20:
                if int(elapsed) % 10 == 0:
                    log(f"等待回答... {elapsed:.0f}s")
                # 诊断：30s 后打印页面可见文字（看 ChatGPT 到底输出了没）
                if int(elapsed) == 30:
                    try:
                        dump = page.evaluate("() => Array.from(document.querySelectorAll('[class*=\"message\"], [class*=\"conversation\"]')).map(e => e.innerText.slice(0,100)).join('\\n').slice(0,500)") or "(空)"
                        log(f"[页面诊断] {dump[:200]}")
                    except Exception as e2:
                        log(f"[页面诊断] {e2}")
                # 超过 90 秒无回答 → 刷新页面重新发送
                if elapsed > 90 and not retried:
                    log("90s 无回答，刷新页面重试...")
                    retried = True
                    try:
                        page.goto(GPT_URL, timeout=60000)
                        # 等输入框出现，最长 20 秒
                        for _ in range(20):
                            time.sleep(1)
                            inp = _find_input(page)
                            if inp:
                                break
                        if inp:
                            _human_type(page, inp, query, persona)
                            time.sleep(0.5)
                            send_btn = _find_send(page)
                            if send_btn and _human_click(page, send_btn, persona):
                                log("已重新发送 (点击按钮)")
                            else:
                                page.keyboard.press("Enter")
                                log("已重新发送 (Enter)")
                        else:
                            log("重试: 找不到输入框，跳过")
                    except Exception:
                        pass
                    continue
                continue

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

    except _FallbackSignal:
        need_fallback = True
    except Exception as e:
        try:
            page.screenshot(path=os.path.expanduser("~/Desktop/gpt-error.png"))
            log("错误截图: ~/Desktop/gpt-error.png")
        except Exception:
            pass
        need_fallback = True
        fb_reason = f"异常({e})"
        log(f"GPT 异常: {e}")
    finally:
        try:
            if browser_or_ctx is not None and not edge:
                browser_or_ctx.close()
            # edge 模式：保留 Edge 进程（通过 CDP 复用，Hoxx 不断线）
        except Exception:
            pass
        try:
            p.stop()
        except Exception:
            pass

    if need_fallback:
        log(f"GPT 不可用 ({fb_reason}), 降级到 DeepSeek...")
        return _fallback_deepseek(query)

    if not answer and prev:
        answer = prev
        log(f"超时强制提取 ({len(answer)}字)")

    if not answer:
        log("GPT 未提取到回答，降级到 DeepSeek...")
        return _fallback_deepseek(query)

    answer = _clean_answer(answer)
    log(f"ok ({elapsed:.0f}s, {len(answer)}字)")

    if raw:
        print(answer)
    return {"ok": True, "answer": answer, "model": "gpt"}


def save_cookies_from_file(cookies_path: str) -> None:
    """把浏览器导出的 Cookie JSON 转成 Playwright storage_state"""
    with open(cookies_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    cookies = raw.get("cookies", raw) if isinstance(raw, dict) else raw

    _SAME = {"no_restriction": "None", "lax": "Lax", "strict": "Strict"}

    out = []
    for c in cookies:
        d = {
            "name": c["name"],
            "value": c["value"],
            "domain": c["domain"],
            "path": c.get("path", "/"),
            "secure": bool(c.get("secure", False)),
            "httpOnly": bool(c.get("httpOnly", False)),
        }
        ss = c.get("sameSite", "Lax")
        d["sameSite"] = _SAME.get(ss, ss.capitalize() if ss else "Lax")
        if c.get("session"):
            d["expires"] = -1
        else:
            ed = c.get("expirationDate")
            d["expires"] = int(ed) if ed else -1
        out.append(d)

    state = {"cookies": out, "origins": []}
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    log(f"Cookie 已保存: {STATE_FILE} ({len(out)} 条)")


def _build_parser() -> ArgumentParser:
    parser = ArgumentParser(description="GPT (ChatGPT) Web 搜索")
    parser.add_argument("query", nargs="?")
    parser.add_argument("-r", "--raw", action="store_true")
    parser.add_argument("-j", "--json", action="store_true")
    parser.add_argument("--no-headless", action="store_true")
    parser.add_argument("--edge", action="store_true",
                        help="用本机 Edge 浏览器（复用 Hoxx 扩展 + 已登录 ChatGPT）")
    parser.add_argument("--debug", action="store_true", help="失败时保存截图")
    parser.add_argument("--save-cookies", metavar="FILE",
                        help="从浏览器导出的 Cookie JSON 转成 storage_state")
    return parser


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    if args.save_cookies:
        save_cookies_from_file(args.save_cookies)
        return

    query = args.query
    if not query:
        if not sys.stdin.isatty():
            query = sys.stdin.read().strip()
        else:
            parser.print_usage()
            return

    result = search(query, headless=not args.no_headless, raw=args.raw,
                    debug=args.debug, edge=args.edge)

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
