"""知乎发布 — Playwright + Draft.js"""
import os, time, re
from .base import BasePlatform, get_platform_cookies, update_platform_cookies

class ZhihuPlatform(BasePlatform):
    name = "zhihu"
    display_name = "知乎"

    WRITE_URL = "https://zhuanlan.zhihu.com/write"
    COOKIE_KEYS = ["z_c0", "d_c0", "xsrf", "auth_token"]

    MAX_TITLE = 60
    LOGIN_TIMEOUT = 120

    def _inject_cookies(self, context):
        cookies = get_platform_cookies("zhihu")
        if not cookies.get("z_c0"):
            return False
        for key in self.COOKIE_KEYS:
            value = cookies.get(key)
            if value:
                context.add_cookies([{
                    "name": key,
                    "value": str(value),
                    "domain": ".zhihu.com",
                    "path": "/",
                }])
        return True

    def _fill_title(self, page, title):
        el = page.wait_for_selector(
            'textarea[placeholder*="请输入标题"], '
            'textarea[class*="title"], '
            '.TitleInput textarea, '
            'textarea[name="title"]',
            timeout=10000
        )
        el.click()
        el.fill("")
        self._human_type(page, el, title)

    def _fill_body(self, page, body_md):
        body_text = self._strip_ads(self.md_to_plaintext(body_md))
        el = page.wait_for_selector(
            'div.public-DraftEditor-content[contenteditable="true"]',
            timeout=10000
        )
        el.click()
        self._human_delay(300)
        page.evaluate("""(text) => {
            const el = document.querySelector(
                'div.public-DraftEditor-content[contenteditable="true"]'
            );
            if (!el) return;
            el.focus();
            const ev = new ClipboardEvent('paste', {
                clipboardData: new DataTransfer(),
                bubbles: true, cancelable: true,
            });
            ev.clipboardData.setData('text/plain', text);
            el.dispatchEvent(ev);
        }""", body_text)
        self._human_delay(1000)

    def _strip_ads(self, text: str) -> str:
        lines = text.split("\n")
        clean = []
        for line in lines:
            stripped = line.strip()
            if any(k in stripped for k in ("公众号", "关注微信", "扫码", "引流", "商务合作")):
                continue
            if re.search(r"关注.*公众号|公众号.*关注|微信.*\d{5,}", stripped):
                continue
            clean.append(line)
        return "\n".join(clean)

    def _dismiss_popups(self, page):
        self.dismiss_overlays(page)
        for txt in ("不体验", "我知道了", "关闭", "跳过", "以后再说"):
            btn = page.locator(f'button:has-text("{txt}")')
            if btn.is_visible(timeout=1500):
                btn.click()
                self._human_delay(500)

    def _wait_login(self, page, context):
        if "login" in page.url.lower() or "signin" in page.url.lower():
            self.log("需要登录，等待扫码...")
            start = time.time()
            while "login" in page.url.lower() or "signin" in page.url.lower():
                if time.time() - start > self.LOGIN_TIMEOUT:
                    return self.error("知乎登录超时")
                time.sleep(2)
            cookies = context.cookies()
            update_platform_cookies("zhihu", {c["name"]: c["value"] for c in cookies})
            self.log("Cookie 已更新")

    def publish(self, meta: dict, body_md: str, cover_path: str = None) -> dict:
        title = (meta.get("title") or "").strip()[:self.MAX_TITLE]
        if not title:
            return self.error("标题不能为空")

        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser, context, page = self._launch_browser(p)
            if not self._inject_cookies(context):
                return self.error("知乎 Cookie 未配置")

            try:
                page.goto(self.WRITE_URL, timeout=30000, wait_until="domcontentloaded")
                time.sleep(3)

                current_url = page.url
                if "signin" in current_url or "login" in current_url:
                    self.log("需要登录，请在浏览器中完成登录（手机号+验证码）...")
                    start = time.time()
                    while "signin" in page.url.lower() or "login" in page.url.lower():
                        if time.time() - start > self.LOGIN_TIMEOUT:
                            return self.error("知乎登录超时")
                        time.sleep(2)
                    cookies = context.cookies()
                    update_platform_cookies("zhihu", {c["name"]: c["value"] for c in cookies})
                    self.log("Cookie 已更新")
                    page.goto(self.WRITE_URL, timeout=30000, wait_until="domcontentloaded")
                    time.sleep(3)

                self._dismiss_popups(page)
                self._fill_title(page, title)
                self._fill_body(page, body_md)
                self._random_fidget(page)

                publish_btn = page.locator(
                    'button:has-text("发布文章"), '
                    'button:has-text("发布"), '
                    '[class*="PublishButton"] button, '
                    '[class*="submit-btn"]'
                ).first
                settings_btn = page.locator(
                    'button:has-text("发布设置"), '
                    '[class*="SettingButton"] button'
                ).first

                if publish_btn.is_enabled(timeout=5000):
                    publish_btn.click()
                    self._human_delay(3000)
                elif settings_btn.is_visible(timeout=3000):
                    self.log("通过发布设置发布...")
                    settings_btn.click()
                    self._human_delay(2000)
                    dialog_pub = page.locator(
                        'button.Button--primary:has-text("发布"), '
                        '[class*="PublishPanel"] button:has-text("发布")'
                    )
                    if dialog_pub.is_visible(timeout=5000):
                        dialog_pub.click()
                    else:
                        return self.error("发布对话框中找不到发布按钮")
                    self._human_delay(3000)

                    confirm = page.locator('button:has-text("确认发布")')
                    if confirm.is_visible(timeout=3000):
                        confirm.click()
                        self._human_delay(2000)
                else:
                    self.log("发布按钮不可用，检查页面状态...")
                    self.debug_snapshot(page, "zhihu_no_publish_btn")
                    return self.error("找不到发布按钮")

                time.sleep(3)
                m = re.search(r"/p/(\w+)", page.url)
                if m:
                    url = f"https://zhuanlan.zhihu.com/p/{m.group(1)}"
                    return self.ok({"url": url, "note": "已发布到知乎"})
                text = page.evaluate("document.body.innerText")
                if "发布成功" in text or "文章已发布" in text:
                    return self.ok({"note": "已发布到知乎"})
                return self.ok({"note": "发布操作已完成"})

            except Exception as e:
                self.debug_snapshot(page, "zhihu_error")
                return self.error(f"知乎发布失败: {str(e)}")
            finally:
                browser.close()

    def md_to_plaintext(self, body_md: str) -> str:
        text = body_md
        text = re.sub(r"^(#{2,6})\s+", "", text, flags=re.MULTILINE)
        text = re.sub(r"```[\s\S]*?```", "", text)
        text = re.sub(r"`([^`]+)`", r"\1", text)
        text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
        text = re.sub(r"\*(.+?)\*", r"\1", text)
        text = re.sub(r"\[(.+?)\]\(.+?\)", r"\1", text)
        text = re.sub(r"!\[.*?\]\(.*?\)", "[图片]", text)
        text = re.sub(r"^>\s*", "", text, flags=re.MULTILINE)
        text = re.sub(r"^\s*[-*]\s+", "• ", text, flags=re.MULTILINE)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()

from platforms import register
register(ZhihuPlatform())
