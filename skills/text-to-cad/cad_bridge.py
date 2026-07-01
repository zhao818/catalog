#!/usr/bin/env python3
# ============================================================
# cad_bridge.py — 文件桥接：连接用户输入与 AI 代码生成
# ============================================================
# 此脚本在本机运行，轮询 bridge/input.txt
# 当检测到新输入时，写入 bridge/output.py 和 bridge/done.txt
#
# 用法：
#   python cad_bridge.py                    # 启动轮询
#   python cad_bridge.py --once             # 处理一次就退出
#
# 配合 FreeCAD 宏或 cad_standalone.py 使用
# ============================================================

import os
import sys
import json
import time
import re
import argparse
from pathlib import Path
from datetime import datetime

# ---- 路径 ----
CONFIG_DIR = Path.home() / ".text_to_cad"
BRIDGE_DIR = CONFIG_DIR / "bridge"
BRIDGE_INPUT = BRIDGE_DIR / "input.txt"
BRIDGE_OUTPUT = BRIDGE_DIR / "output.py"
BRIDGE_DONE = BRIDGE_DIR / "done.txt"
BRIDGE_LOG = BRIDGE_DIR / "log.txt"


def log(msg: str):
    timestamp = datetime.now().strftime("%H:%M:%S")
    line = f"[{timestamp}] {msg}"
    print(line)
    with open(BRIDGE_LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def call_llm(prompt: str, config: dict) -> str:
    """调用 LLM API 获取代码"""
    import requests

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {config['api_key']}",
    }
    body = {
        "model": config["model"],
        "messages": [
            {"role": "system", "content": config.get("system_prompt_zh", "")},
            {"role": "user", "content": prompt},
        ],
        "temperature": config.get("temperature", 0.0),
        "max_tokens": config.get("max_tokens", 2048),
    }
    url = f"{config['api_base'].rstrip('/')}/chat/completions"
    resp = requests.post(url, headers=headers, json=body, timeout=60)
    resp.raise_for_status()
    code = resp.json()["choices"][0]["message"]["content"].strip()
    # 清理 markdown 标记
    code = re.sub(r'^```(?:python)?\s*\n?', '', code)
    code = re.sub(r'\n?```\s*$', '', code)
    return code


def load_config():
    config_file = CONFIG_DIR / "config.json"
    if config_file.exists():
        with open(config_file, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def write_output(code: str):
    """写输出文件"""
    BRIDGE_DIR.mkdir(parents=True, exist_ok=True)
    with open(BRIDGE_OUTPUT, "w", encoding="utf-8") as f:
        f.write(code)
    with open(BRIDGE_DONE, "w") as f:
        f.write("ok")
    log(f"✅ 代码已写入 {BRIDGE_OUTPUT.name} ({len(code)} 字符)")


def process_once(config: dict):
    """处理一次输入"""
    if not BRIDGE_INPUT.exists():
        log("⏳ 等待输入...")
        return False

    with open(BRIDGE_INPUT, "r", encoding="utf-8") as f:
        prompt = f.read().strip()

    if not prompt:
        return False

    log(f"📩 收到输入 ({len(prompt)} 字符)")
    code = call_llm(prompt, config)
    write_output(code)
    return True


def run_loop(config: dict):
    """持续轮询"""
    log("🔗 桥接服务启动")
    log(f"  模型: {config.get('model', 'unknown')}")
    log(f"  监听: {BRIDGE_INPUT}")

    processed_mtimes = set()

    try:
        while True:
            if BRIDGE_INPUT.exists():
                mtime = BRIDGE_INPUT.stat().st_mtime
                if mtime not in processed_mtimes:
                    processed_mtimes.add(mtime)
                    # 限制集合大小
                    if len(processed_mtimes) > 100:
                        processed_mtimes = set(sorted(processed_mtimes)[-50:])

                    with open(BRIDGE_INPUT, "r", encoding="utf-8") as f:
                        prompt = f.read().strip()

                    if prompt:
                        try:
                            code = call_llm(prompt, config)
                            write_output(code)
                        except Exception as e:
                            log(f"❌ LLM 调用失败: {e}")
                            with open(BRIDGE_DONE, "w") as f:
                                f.write(f"error: {e}")

            time.sleep(0.5)

    except KeyboardInterrupt:
        log("👋 桥接服务停止")


def main():
    parser = argparse.ArgumentParser(description="Text-to-CAD 桥接服务")
    parser.add_argument("--once", action="store_true", help="只处理一次输入后退出")
    parser.add_argument("--loop", action="store_true", help="持续轮询模式（默认）")
    args = parser.parse_args()

    BRIDGE_DIR.mkdir(parents=True, exist_ok=True)

    config = load_config()
    if not config or not config.get("api_key"):
        print("⚠ 未配置 API Key，请先运行: python cad_standalone.py --setup")
        print("  或手动编辑:", CONFIG_DIR / "config.json")
        sys.exit(1)

    if args.once:
        process_once(config)
    else:
        run_loop(config)


if __name__ == "__main__":
    main()
