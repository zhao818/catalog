"""
闲鱼自动发货 — 检查已付款订单 → 自动发下载链接
==================================================
复用 goofish.py 的 Cookie/Playwright 模式，独立运行。

用法:
  python goofish_delivery.py              # 检查一次
  python goofish_delivery.py --watch       # 持续监控（每5分钟）
  python goofish_delivery.py --dry-run     # 预览，不实际发送
"""
import sys, os, json, time, re
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from platforms.base import get_platform_cookies, update_platform_cookies

GOOFISH_SELL_URL = "https://www.goofish.com/sell"
DELIVERED_FILE = os.path.expanduser("~/.claude/goofish-delivered.json")


def load_delivered():
    if os.path.exists(DELIVERED_FILE):
        with open(DELIVERED_FILE, "r") as f:
            return json.load(f)
    return []


def save_delivered(ids):
    os.makedirs(os.path.dirname(DELIVERED_FILE), exist_ok=True)
    with open(DELIVERED_FILE, "w") as f:
        json.dump(ids, f, indent=2)


def run_delivery(dry_run=False):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("❌ 需要 playwright")
        return

    creds = get_platform_cookies("goofish")
    if not creds:
        print("❌ 未找到闲鱼 Cookie")
        return

    delivery_msg = creds.get("delivery_message",
        "感谢购买！完整版下载链接：https://pan.baidu.com/xxx 提取码：abcd\n"
        "关注公众号「美好需要创造」获取更多AI工具")
    delivery_link = creds.get("delivery_link", "")

    delivered = load_delivered()
    print(f"[goofish_delivery] 已处理 {len(delivered)} 个订单")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(locale="zh-CN", viewport={"width": 1440, "height": 900})

        # Cookie 注入（复用 goofish.py 模式）
        pw_cookies = []
        for name, value in creds.items():
            if value and name not in ("configured_at", "delivery_message", "delivery_link"):
                pw_cookies.append({"name": name, "value": str(value),
                                   "domain": ".goofish.com", "path": "/"})
        context.add_cookies(pw_cookies)
        print(f"[goofish_delivery] 已注入 {len(pw_cookies)} 个 Cookie")

        page = context.new_page()

        try:
            # 打开已卖出的宝贝
            page.goto(GOOFISH_SELL_URL, timeout=30000)
            page.wait_for_load_state("networkidle")
            time.sleep(3)

            # 查找订单列表
            orders = page.locator('[class*="order"], [class*="item"], [class*="card"]')
            count = orders.count()
            print(f"[goofish_delivery] 找到 {count} 个订单")

            new_delivered = 0
            for i in range(count):
                try:
                    order = orders.nth(i)
                    order_text = order.inner_text()

                    # 检查是否已付款/待发货
                    if not re.search(r"已付款|待发货|等待发货", order_text):
                        continue

                    # 提取订单ID
                    order_id = ""
                    id_match = re.search(r"订单[号号]?[：:\s]*(\d+)", order_text)
                    if id_match:
                        order_id = id_match.group(1)
                    else:
                        order_id = str(hash(order_text))[-12:]

                    if order_id in delivered:
                        continue

                    print(f"[goofish_delivery] 发现新订单: {order_id}")

                    if not dry_run:
                        # 点击"联系买家"或"发送消息"
                        contact_btn = order.locator('button:has-text("联系"), button:has-text("发送"), [class*="contact"]').first
                        if contact_btn.count() > 0 and contact_btn.is_visible():
                            contact_btn.click()
                            time.sleep(2)

                            # 找到聊天输入框并发送消息
                            chat_input = page.locator('[contenteditable="true"], textarea, [class*="chat"] input').first
                            if chat_input.count() > 0:
                                chat_input.fill(delivery_msg)
                                time.sleep(0.5)
                                send_btn = page.locator('button:has-text("发送")').first
                                if send_btn.count() > 0:
                                    send_btn.click()
                                    print(f"[goofish_delivery] ✅ 已发送: {order_id}")
                                    new_delivered += 1
                                time.sleep(2)
                            else:
                                print(f"[goofish_delivery] ⚠️ 找不到聊天输入框: {order_id}")
                        else:
                            print(f"[goofish_delivery] ⚠️ 找不到联系按钮: {order_id}")

                    delivered.append(order_id)
                    time.sleep(1)
                except Exception as e:
                    print(f"[goofish_delivery] ⚠️ 订单 {i} 处理异常: {e}")
                    continue

            save_delivered(delivered)
            print(f"[goofish_delivery] 完成: 新发货 {new_delivered}, 累计 {len(delivered)}")

        except Exception as e:
            print(f"❌ 异常: {e}")
        finally:
            browser.close()


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--watch", action="store_true", help="持续监控")
    parser.add_argument("--dry-run", action="store_true", help="预览模式")
    args = parser.parse_args()

    if args.watch:
        print("[goofish_delivery] 持续监控中（每5分钟）...")
        while True:
            run_delivery(dry_run=args.dry_run)
            time.sleep(300)
    else:
        run_delivery(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
