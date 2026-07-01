"""
小红书创作者平台自动发布脚本
使用已登录的 cookie session 调用内部 API
"""
import requests
import json
import time
import re
from pathlib import Path

# ========== 从浏览器提取的 Cookie ==========
COOKIES = {
    "web_session": "0400698f74b39f5669eb99bd02384b297e4314",
    "a1": "19eea9883799hfoar3mv2jocd2280bqxm79v03pup50000224668",
    "webId": "0168804b28eeac99b1b90884fcaf9076",
    "x-user-id-creator.xiaohongshu.com": "5e00f0d700000000010039bd",
    "access-token-creator.xiaohongshu.com": "customer.creator.AT-68c5176549180944069754893gkovcurnpxpx9sz",
    "galaxy.creator.beaker.session.id": "1782299507842015966263",
    "galaxy_creator_session_id": "vbRAtrFuqsQjQhzdgQTsNQENw7eQWwVuDG7p",
    "id_token": "VjEAALLKl53l5emdoTRFwDc7eJK/5kpxdrpHmS/KvbUAoqZ2RbL0r27ErAR9mPd+BlbixItpfPSxsTQbAChXMxIzTp2ljA9oipog66MaueVXXp5/fIqdsXnfRGBksT9H8qCaioYM",
    "x-rednote-datactry": "CN",
    "x-rednote-holderctry": "CN",
    "xsecappid": "ugc",
    "customerClientId": "170390555472520",
    "customer-sso-sid": "68c5176549180944069754886n7b7uxkjdbew0jm",
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Origin": "https://creator.xiaohongshu.com",
    "Referer": "https://creator.xiaohongshu.com/publish/publish",
    "Content-Type": "application/json;charset=UTF-8",
    "sec-ch-ua": '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
    "sec-ch-ua-platform": '"Windows"',
}

SESSION = requests.Session()
for k, v in COOKIES.items():
    SESSION.cookies.set(k, v)

BASE_URL = "https://creator.xiaohongshu.com"

def test_auth():
    """测试认证是否有效"""
    print("=" * 50)
    print("🔍 测试认证状态...")

    # 获取用户信息
    resp = SESSION.get(
        f"{BASE_URL}/api/sns/web/v1/user/me",
        headers=HEADERS,
        timeout=30
    )
    print(f"  GET /api/sns/web/v1/user/me → {resp.status_code}")
    if resp.status_code == 200:
        data = resp.json()
        if data.get("success"):
            user = data.get("data", {}).get("user", data.get("data", {}))
            print(f"  ✅ 已登录！用户ID: {user.get('id', 'N/A')}")
            print(f"  昵称: {user.get('nickname', user.get('name', 'N/A'))}")
            return True, data
        else:
            print(f"  ⚠️ API返回success=false: {data.get('msg', '')}")
    else:
        print(f"  ❌ 认证失败: {resp.status_code} {resp.text[:200]}")

    # 尝试其他可能的端点
    alt_endpoints = [
        "/api/sns/web/v1/user/info",
        "/web_api/sns/v1/user/me",
        "/api/sns/v1/user/me",
        "/api/sns/web/v2/user/me",
    ]
    for ep in alt_endpoints:
        try:
            resp = SESSION.get(f"{BASE_URL}{ep}", headers=HEADERS, timeout=10)
            print(f"  GET {ep} → {resp.status_code}")
            if resp.status_code == 200:
                print(f"    Response: {resp.text[:200]}")
        except:
            pass

    return False, None

def list_drafts():
    """列出草稿"""
    print("\n📋 获取草稿列表...")

    endpoints = [
        "/api/sns/web/v1/note/drafts",
        "/web_api/sns/v1/note/drafts",
        "/api/sns/v1/creator/draft/list",
    ]

    for ep in endpoints:
        try:
            resp = SESSION.get(f"{BASE_URL}{ep}", headers=HEADERS, timeout=10)
            print(f"  GET {ep} → {resp.status_code}")
            if resp.status_code == 200:
                print(f"    Response: {resp.text[:300]}")
        except Exception as e:
            print(f"  GET {ep} → Error: {e}")

def try_publish_note(title, content, topics=None, note_type="video"):
    """
    尝试发布笔记

    Args:
        title: 标题（最多20个中文字符）
        content: 正文内容
        topics: 话题标签列表
        note_type: "video" 或 "image"
    """
    print(f"\n🚀 尝试发布笔记...")
    print(f"  标题: {title}")
    print(f"  正文长度: {len(content)}字符")
    print(f"  类型: {note_type}")

    # 可能的发布 API 端点（web版内部API，非开放平台）
    publish_endpoints = [
        "/api/sns/web/v1/note",
        "/web_api/sns/v1/note",
        "/api/sns/v1/note/publish",
        "/api/sns/web/v1/creator/note/publish",
    ]

    payload = {
        "title": title,
        "desc": content,
        "content": content,
        "type": note_type,
        "topics": topics or [],
        "post_loc": "CN",
    }

    for ep in publish_endpoints:
        try:
            resp = SESSION.post(
                f"{BASE_URL}{ep}",
                headers=HEADERS,
                json=payload,
                timeout=30
            )
            print(f"  POST {ep} → {resp.status_code}")
            if resp.status_code == 200:
                print(f"    ✅ Response: {resp.text[:500]}")
            elif resp.status_code == 201:
                print(f"    ✅ Created: {resp.text[:500]}")
            else:
                print(f"    Response: {resp.text[:300]}")
        except Exception as e:
            print(f"  POST {ep} → Error: {e}")

def try_web_upload():
    """尝试获取上传凭证"""
    print("\n📤 测试上传凭证...")

    upload_endpoints = [
        "/api/sns/web/v1/upload/perm",
        "/web_api/sns/v1/upload/perm",
        "/api/sns/v1/upload/token",
    ]

    for ep in upload_endpoints:
        try:
            resp = SESSION.get(f"{BASE_URL}{ep}", headers=HEADERS, timeout=10)
            print(f"  GET {ep} → {resp.status_code}")
            if resp.status_code == 200:
                print(f"    Response: {resp.text[:300]}")
        except Exception as e:
            print(f"  GET {ep} → Error: {e}")

if __name__ == "__main__":
    print("🟥 小红书创作者平台自动发布测试")
    print("=" * 50)

    # Step 1: 测试认证
    ok, user_data = test_auth()

    if ok:
        # Step 2: 获取草稿
        list_drafts()

        # Step 3: 测试上传
        try_web_upload()

        # Step 4: 尝试发布 (先发空草稿测试)
        # try_publish_note("测试标题", "测试正文内容", ["#测试"])

    else:
        print("\n❌ 认证失败。可能原因：")
        print("  1. Cookie 已过期（web_session通常有较长的有效期）")
        print("  2. API 端点已变更")
        print("  3. 需要额外的 CSRF token")
        print("\n🔧 建议：重新登录小红书创作者平台后，重新导出 cookie")
