"""掘金发布 — Playwright + ByteMD/CodeMirror"""
import os, time, re
from .base import BasePlatform, get_platform_cookies, update_platform_cookies

class JuejinPlatform(BasePlatform):
    name = "juejin"
    display_name = "掘金"

    WRITE_URL = "https://juejin.cn/editor/drafts/new"
    COOKIE_KEYS = ["sessionid", "csrftoken", "device_id"]

    MAX_TITLE = 80
    LOGIN_TIMEOUT = 120

    def _inject_cookies(self, context):
        cookies = get_platform_cookies("juejin")
        if not cookies.get("sessionid"):
            return False
        for key in self.COOKIE_KEYS:
            value = cookies.get(key)
            if value:
                context.add_cookies([{
                    "name": key,
                    "value": str(value),
                    "domain": ".juejin.cn",
                    "path": "/",
                }])
        return True

    def _fill_title(self, page, title):
        el = page.wait_for_selector('input[placeholder*="标题"]', timeout=30000)
        el.click()
        el.fill("")
        self._human_type(page, el, title)

    def _fill_body(self, page, body_md):
        click_target = page.locator('.bytemd-editor, .CodeMirror, .CodeMirror-scroll').first
        click_target.click(timeout=10000)
        self._human_delay(500)
        page.evaluate("""(text) => {
            const cm = document.querySelector('.CodeMirror');
            if (cm && cm.CodeMirror) {
                cm.CodeMirror.setValue(text);
                return;
            }
            const editor = document.querySelector('.bytemd-editor');
            if (editor) {
                editor.focus();
                const ev = new ClipboardEvent('paste', {
                    clipboardData: new DataTransfer(),
                    bubbles: true, cancelable: true,
                });
                ev.clipboardData.setData('text/plain', text);
                editor.dispatchEvent(ev);
            }
        }""", body_md)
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
        if "login" in page.url.lower() or "passport" in page.url.lower():
            self.log("需要登录，等待扫码...")
            start = time.time()
            while "login" in page.url.lower() or "passport" in page.url.lower():
                if time.time() - start > self.LOGIN_TIMEOUT:
                    return self.error("掘金登录超时")
                time.sleep(2)
            cookies = context.cookies()
            update_platform_cookies("juejin", {c["name"]: c["value"] for c in cookies})
            self.log("Cookie 已更新")

    def _fill_publish_dialog(self, page):
        """选择分类 + 填写标签"""
        try:
            page.evaluate("""() => {
                const items = document.querySelectorAll('.category-list .item');
                for (const item of items) {
                    const t = item.textContent.trim();
                    if (t === '后端' || t === '前端' || t === '人工智能') {
                        item.click();
                        return true;
                    }
                }
                return false;
            }""")
            self.log("已选择分类")
        except Exception as e:
            self.log(f"分类选择失败: {e}")
        self._human_delay(500)

        sel = page.locator('.tag-input .byte-select, .byte-select').first
        try:
            sel.wait_for(state="visible", timeout=5000)
        except:
            self.log("标签选择器不可见")
            return

        sel.click()
        self._human_delay(1000)

        for attempt in range(5):
            dd = page.locator('.byte-select-dropdown').first
            try:
                dd.wait_for(state="visible", timeout=2000)
            except:
                sel.click()
                self._human_delay(1000)
                continue

            opts = dd.locator('li.byte-select-option, .byte-select-option')
            count = opts.count()
            self.log(f"标签选项: {count}")
            if count == 0:
                page.keyboard.type("a", delay=30)
                self._human_delay(1000)
                continue

            for i in range(count):
                txt = opts.nth(i).text_content()
                if txt and txt.strip() and txt.strip() != '#':
                    opts.nth(i).click()
                    self._human_delay(1000)
                    # 检查标签是否已添加：看 byte-select 内是否出现 tag 标签
                    tag = page.locator('.byte-select .byte-tag, .byte-select__tags .el-tag, .tag-item').first
                    if tag.is_visible(timeout=2000):
                        self.log("已选择标签")
                        return
                    self.log(f"标签点击未生效，重试...")
                    sel.click()
                    self._human_delay(1000)
                    continue
            page.keyboard.type("s", delay=30)
            self._human_delay(1000)
        self.log("标签未选到（可能已够）")

    def publish(self, meta: dict, body_md: str, cover_path: str = None) -> dict:
        title = (meta.get("title") or "").strip()[:self.MAX_TITLE]
        if not title:
            return self.error("标题不能为空")

        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser, context, page = self._launch_browser(p)
            if not self._inject_cookies(context):
                return self.error("掘金 Cookie 未配置")

            try:
                page.goto(self.WRITE_URL, timeout=60000, wait_until="domcontentloaded")
                time.sleep(5)
                page.wait_for_load_state("networkidle", timeout=30000)

                r = self._wait_login(page, context)
                if isinstance(r, dict):
                    return r

                self._dismiss_popups(page)
                time.sleep(2)
                self._fill_title(page, title)
                self._fill_body(page, body_md)
                self._random_fidget(page)

                publish_btn = page.locator('button.xitu-btn:has-text("发布")')
                if not publish_btn.is_visible(timeout=5000):
                    publish_btn = page.locator('button:has-text("发布")').first
                if publish_btn.is_visible(timeout=3000):
                    self.log("点击发布按钮...")
                    publish_btn.click()
                    time.sleep(2)

                    draft_id = None
                    m = re.search(r"/drafts/(\d+)", page.url)
                    if m:
                        draft_id = m.group(1)

                    confirm = page.locator('button:has-text("确定并发布")')
                    try:
                        confirm.wait_for(state="visible", timeout=10000)
                        self.log("发布对话框已打开")
                        self._human_delay(1000)
                        self._fill_publish_dialog(page)
                        self._human_delay(1000)
                        with page.expect_navigation(timeout=30000):
                            confirm.click()
                        self.log("已点击确定并发布，导航完成")
                    except:
                        pass
                    time.sleep(2)

                    m = re.search(r"/article/(\d+)", page.url)
                    if m:
                        url = f"https://juejin.cn/article/{m.group(1)}"
                        return self.ok({"url": url, "note": "已发布到掘金"})

                    new_draft = re.search(r"/drafts/(\d+)", page.url)
                    if new_draft:
                        if new_draft.group(1) != draft_id and draft_id:
                            url = f"https://juejin.cn/article/{draft_id}"
                            return self.ok({"url": url, "note": "已发布到掘金"})

                    if "draft" not in page.url:
                        return self.ok({"note": "已发布到掘金", "url": page.url})
                    return self.ok({"note": "已发布到掘金"})

                return self.error("找不到发布按钮")

            except Exception as e:
                self.debug_snapshot(page, "juejin_error")
                return self.error(f"掘金发布失败: {str(e)}")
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
register(JuejinPlatform())
