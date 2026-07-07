"""
API 可用性监测 — 测试多个 AI API 端点是否响应 HTTP 200，测响应时间

用法:
    python api_monitor.py                    # 测试所有配置的 API
    python api_monitor.py --list             # 列出配置
    python api_monitor.py deepseek mimocode  # 只测指定的
    python api_monitor.py --watch            # 持续监测（每 60 秒一次）
"""

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    import requests
except ImportError:
    print("需要 requests 库: pip install requests")
    sys.exit(1)

# 自动加载项目 .env
for env_path in [Path("H:/anzhuo/deepseek-autogen-app/.env"),
                 Path("H:/world-corner-blog/.env"),
                 Path.cwd() / ".env"]:
    if env_path.exists():
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip())

# ── API 端点配置 ──────────────────────────────────────────
# name: (url_suffix, api_key_env, model, display_name)
# url_suffix 拼在 base_url 后面，用来做 /v1/chat/completions 请求
# api_key_env 是环境变量名
ENDPOINTS = {
    "deepseek": {
        "base_url": "https://api.deepseek.com",
        "api_key_env": "DEEPSEEK_API_KEY",
        "model": "deepseek-chat",
        "name": "DeepSeek",
    },
    "mimocode": {
        "base_url": "https://api.xiaomimimo.com/v1",
        "api_key_env": "MIMOCODE_API_KEY",
        "model": "mO-v2.5Pro",
        "name": "MiMo Code",
    },
    "dashscope": {
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "api_key_env": "DASHSCOPE_API_KEY",
        "model": "qwen-plus",
        "name": "阿里 DashScope",
    },
    "doubao": {
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "api_key_env": "DOUBAO_API_KEY",
        "model": "doubao-seed-2-0-lite-260428",
        "name": "豆包（火山引擎）",
    },
}

TEST_PROMPT = "回复一个字：好"
TIMEOUT = 15


def test_endpoint(name: str, cfg: dict) -> dict:
    """测试单个 API 端点，返回结果字典"""
    api_key = os.getenv(cfg["api_key_env"])
    if not api_key:
        return {
            "name": cfg["name"],
            "key": name,
            "status": "✗ 无密钥",
            "code": None,
            "time_ms": None,
            "error": f"环境变量 {cfg['api_key_env']} 未设置",
        }

    proxies = {}
    for p in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        if os.getenv(p):
            proxies[p.lower()] = os.getenv(p)
            break

    url = f"{cfg['base_url'].rstrip('/')}/chat/completions"
    payload = {
        "model": cfg["model"],
        "messages": [{"role": "user", "content": TEST_PROMPT}],
        "max_tokens": 10,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    start = time.time()
    try:
        resp = requests.post(url, json=payload, headers=headers,
                             proxies=proxies if proxies else None,
                             timeout=TIMEOUT)
        elapsed = (time.time() - start) * 1000
        code = resp.status_code

        if code == 200:
            body = resp.json()
            content = ""
            try:
                content = body["choices"][0]["message"]["content"]
            except (KeyError, IndexError):
                pass
            return {
                "name": cfg["name"],
                "key": name,
                "status": "✓ 正常",
                "code": code,
                "time_ms": round(elapsed, 1),
                "reply": content.strip(),
            }
        else:
            detail = resp.text[:100] if resp.text else ""
            return {
                "name": cfg["name"],
                "key": name,
                "status": f"✗ {code}",
                "code": code,
                "time_ms": round(elapsed, 1),
                "error": f"HTTP {code}: {detail}",
            }
    except requests.exceptions.Timeout:
        return {
            "name": cfg["name"],
            "key": name,
            "status": "✗ 超时",
            "code": None,
            "time_ms": round((time.time() - start) * 1000, 1),
            "error": f"超过 {TIMEOUT} 秒无响应",
        }
    except requests.exceptions.ConnectionError as e:
        return {
            "name": cfg["name"],
            "key": name,
            "status": "✗ 连接失败",
            "code": None,
            "time_ms": round((time.time() - start) * 1000, 1),
            "error": str(e)[:100],
        }
    except Exception as e:
        return {
            "name": cfg["name"],
            "key": name,
            "status": "✗ 异常",
            "code": None,
            "time_ms": round((time.time() - start) * 1000, 1),
            "error": str(e)[:100],
        }


# ── 打印 ──────────────────────────────────────────────────

def print_report(results: list[dict]):
    """打印表格"""
    print()
    print(f"{'API':<20} {'状态':<16} {'耗时(ms)':<10} {'详情'}")
    print("-" * 70)
    ok_count = 0
    for r in sorted(results, key=lambda x: x.get("time_ms") or 9999):
        detail = r.get("reply") or r.get("error") or ""
        status_icon = "✓" if r["status"].startswith("✓") else "✗"
        if r["status"].startswith("✓"):
            ok_count += 1
        time_str = f"{r['time_ms']:.0f}" if r["time_ms"] is not None else "-"
        print(f"{r['name']:<20} {r['status']:<16} {time_str:<10} {detail[:50]}")

    print()
    total = len(results)
    print(f"  可用: {ok_count}/{total}  |  不可用: {total - ok_count}/{total}")
    print()


def format_json_summary(results: list[dict]) -> str:
    """JSON 输出，供其他程序调"""
    return json.dumps({
        "timestamp": datetime.now().isoformat(),
        "total": len(results),
        "available": sum(1 for r in results if r["status"].startswith("✓")),
        "results": results,
    }, ensure_ascii=False, indent=2)


# ── 主逻辑 ────────────────────────────────────────────────

def main():
    import argparse

    parser = argparse.ArgumentParser(description="AI API 可用性监测")
    parser.add_argument("apis", nargs="*", help="要测试的 API 名称（默认全部）")
    parser.add_argument("--list", action="store_true", help="列出所有已配 API")
    parser.add_argument("--json", action="store_true", help="JSON 格式输出")
    parser.add_argument("--watch", type=int, nargs="?", const=60, metavar="N",
                        help="持续监测，每隔 N 秒（默认 60）")
    args = parser.parse_args()

    if args.list:
        print(f"\n已配置 API 端点 ({len(ENDPOINTS)} 个):\n")
        for k, v in ENDPOINTS.items():
            key_ok = "✓" if os.getenv(v["api_key_env"]) else "✗"
            print(f"  {k:<12} → {v['name']:<16} {v['base_url']:<45} 密钥: {key_ok}")
        print()
        return

    if args.apis:
        to_test = {}
        for a in args.apis:
            if a in ENDPOINTS:
                to_test[a] = ENDPOINTS[a]
            else:
                print(f"  ⚠ 未知 API: {a}，跳过")
        if not to_test:
            print("  ✗ 未匹配到任何已知 API")
            sys.exit(1)
    else:
        to_test = ENDPOINTS

    def run_once():
        results = [test_endpoint(k, v) for k, v in to_test.items()]
        if args.json:
            return format_json_summary(results)
        print_report(results)
        return None

    if args.watch:
        print(f"\n  ⏱  持续监测模式，每 {args.watch} 秒一次 (Ctrl+C 停止)\n")
        try:
            while True:
                now = datetime.now().strftime("%H:%M:%S")
                print(f"[{now}]")
                result = run_once()
                if result:
                    print(result)
                time.sleep(args.watch)
        except KeyboardInterrupt:
            print("\n  已停止")
    else:
        result = run_once()
        if args.json:
            print(result)


if __name__ == "__main__":
    main()
