# -*- coding: utf-8 -*-
"""Clash Verge 流量监控守护。

- 随 Clash 运行：读 sidecar 内核日志里的 [TCP]/[UDP] 行
- 发现「不该走节点却走了」的域名 → 记日志，可选自动加 DIRECT
- 发现 PAC/省流量配置被冲掉 → 自动 re-apply

用法:
  python monitor.py              # 前台运行
  python monitor.py --once       # 扫一遍日志退出
  python monitor.py --auto-fix # 发现浪费流量时自动加直连并提示
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

BASE = Path(os.environ.get("APPDATA", "")) / "io.github.clash-verge-rev.clash-verge-rev"
SIDECAR = BASE / "logs" / "sidecar" / "sidecar_latest.log"
VERGE = BASE / "verge.yaml"
STATE_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "clash-save-traffic"
STATE_FILE = STATE_DIR / "monitor-state.json"
REPORT_FILE = STATE_DIR / "suspects.jsonl"
MONITOR_LOG = STATE_DIR / "monitor.log"
APPLY = Path(__file__).resolve().parent / "apply.py"

# 这些走节点是正常的（白名单关键词）
OK_PROXY = re.compile(
    r"google|gmail|gstatic|youtube|youtu\.be|ggpht|gvt[0-2]|googleapis|blogspot|"
    r"github|npmjs|openai|chatgpt|anthropic|claude|grok|x\.ai|"
    r"twitter|twimg|facebook|fbcdn|instagram|whatsapp|telegram|t\.me|telegra|"
    r"discord|reddit|wikipedia|wikimedia|dropbox|pixiv|twitch|notion|"
    r"spotify|stackoverflow|v2ex|steamcommunity|medium|chromium|oaistatic|"
    r"oaiusercontent|signal\.org|binance|okx",
    re.I,
)

# 这些走节点 = 浪费流量（应直连）
WASTE = re.compile(
    r"windows\.com|windows\.net|windowsupdate|microsoft\.com|office\.com|office365|"
    r"live\.com|msn\.com|msedge\.net|sfx\.ms|"
    r"baidu|qq\.com|gtimg|tencent|taobao|tmall|aliyun|alicdn|alipay|"
    r"bilibili|hdslb|douyin|bytedance|zhihu|zhimg|jd\.com|163\.com|weibo|"
    r"xiaohongshu|xiaomi|\.mi\.com|huawei|csdn|gitee|"
    r"apple\.com|icloud|cdn-apple|mzstatic|"
    r"akamaized|akamaihd|cloudfront\.net|fastly\.net|adobe\.com|"
    r"amazon\.com|amazonaws|cloudflare|"
    r"byteimg|snssdk|pstatp|feishu|dingtalk|"
    r"\.cn$|\.com\.cn$",
    re.I,
)

# sidecar 连接行
# [TCP] 127.0.0.1:123(app.exe) --> host:443 match Rule using Group[Node]
CONN_RE = re.compile(
    r"\[(?P<proto>TCP|UDP)\]\s+"
    r"(?P<src>[^\s]+)"
    r"(?:\((?P<app>[^)]+)\))?"
    r"\s+-->\s+"
    r"(?P<host>[^:]+):(?P<port>\d+)"
    r"\s+match\s+(?P<rule>.+?)"
    r"\s+using\s+(?P<chain>.+?)"
    r'"?\s*$'
)

PADDING_RE = re.compile(r"Update padding failed")


def log(msg: str) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    with MONITOR_LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"offset": 0, "inode": None, "auto_fixed": [], "padding_count": 0}


def save_state(st: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def is_direct(chain: str) -> bool:
    c = chain.strip()
    return c == "DIRECT" or c.startswith("DIRECT") or "[DIRECT]" in c


def is_waste(host: str, chain: str) -> bool:
    if is_direct(chain):
        return False
    if OK_PROXY.search(host):
        return False
    if WASTE.search(host):
        return True
    # 非白名单且走了节点 → 记为可疑（不一定立刻改）
    return True


def severity(host: str) -> str:
    if WASTE.search(host):
        return "waste"  # 明确浪费
    return "suspect"  # 不在白名单


def check_config_drift() -> bool:
    """PAC/省流量被冲掉返回 True。"""
    if not VERGE.exists():
        return True
    t = VERGE.read_text(encoding="utf-8", errors="ignore")
    if not re.search(r"^proxy_auto_config:\s*true", t, re.M):
        return True
    if t.count('return "DIRECT"') < 2:
        return True
    if "*.cn" not in t:
        return True
    return False


def run_apply() -> None:
    log("CONFIG DRIFT → running apply.py")
    subprocess.run([sys.executable, str(APPLY), "--no-restart"], check=False)
    # 不自动重启整个 Clash（太猛）；只修文件，下次订阅刷新/手动重载生效
    # 若 PAC 已挂上 Verge 内存，仍需用户开着系统代理时重载
    log("apply.py done (no restart). 若流量仍异常请 /省流量 完整应用")


def auto_fix_host(host: str) -> None:
    """把浪费域名写入 rules enhancer prepend DIRECT。"""
    rules = BASE / "profiles" / "rii4I6SoQvd4.yaml"
    # 取后缀两段
    parts = host.lower().strip(".").split(".")
    if len(parts) >= 2:
        suffix = ".".join(parts[-2:])
    else:
        suffix = host.lower()
    line = f"  - DOMAIN-SUFFIX,{suffix},DIRECT"
    if not rules.exists():
        return
    t = rules.read_text(encoding="utf-8")
    if f"DOMAIN-SUFFIX,{suffix},DIRECT" in t:
        return
    if "prepend:" in t:
        t = t.replace("prepend:\n", f"prepend:\n{line}\n", 1)
    else:
        t = f"prepend:\n{line}\n" + t
    rules.write_text(t, encoding="utf-8")
    log(f"AUTO-FIX prepend DIRECT: {suffix}")


def parse_and_handle(line: str, auto_fix: bool, stats: dict, st: dict) -> None:
    if PADDING_RE.search(line):
        stats["padding"] += 1
        st["padding_count"] = st.get("padding_count", 0) + 1
        return

    m = CONN_RE.search(line)
    if not m:
        return

    host = m.group("host")
    chain = m.group("chain")
    app = m.group("app") or "?"
    rule = m.group("rule")
    proto = m.group("proto")
    stats["conns"] += 1

    if is_direct(chain):
        stats["direct"] += 1
        return

    stats["proxy"] += 1
    if OK_PROXY.search(host):
        stats["proxy_ok"] += 1
        return

    sev = severity(host)
    stats[sev] += 1
    key = f"{host}|{app}"
    stats["hosts"][key] += 1

    rec = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "sev": sev,
        "host": host,
        "app": app,
        "rule": rule,
        "chain": chain,
        "proto": proto,
    }
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with REPORT_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    if stats["hosts"][key] == 1 or stats["hosts"][key] % 20 == 0:
        log(f"{sev.upper()} {proto} {app} -> {host} via {chain[:60]} rule={rule}")

    if auto_fix and sev == "waste":
        fixed = set(st.get("auto_fixed") or [])
        suf = ".".join(host.lower().split(".")[-2:]) if "." in host else host.lower()
        if suf not in fixed:
            auto_fix_host(host)
            fixed.add(suf)
            st["auto_fixed"] = sorted(fixed)


def read_new_lines(st: dict) -> list[str]:
    if not SIDECAR.exists():
        return []
    size = SIDECAR.stat().st_size
    offset = int(st.get("offset") or 0)
    if offset > size:
        offset = 0  # 日志轮转
    with SIDECAR.open("r", encoding="utf-8", errors="ignore") as f:
        f.seek(offset)
        data = f.read()
        st["offset"] = f.tell()
    if not data:
        return []
    return data.splitlines()


def summarize_sidecar_once() -> None:
    """一次性扫当前 sidecar 日志。"""
    if not SIDECAR.exists():
        print("no sidecar log:", SIDECAR)
        return
    text = SIDECAR.read_text(encoding="utf-8", errors="ignore")
    stats = defaultdict(int)
    hosts = defaultdict(int)
    stats["hosts"] = hosts
    padding = 0
    for line in text.splitlines():
        if PADDING_RE.search(line):
            padding += 1
            continue
        m = CONN_RE.search(line)
        if not m:
            continue
        host, chain, app = m.group("host"), m.group("chain"), m.group("app") or "?"
        stats["conns"] += 1
        if is_direct(chain):
            stats["direct"] += 1
        elif OK_PROXY.search(host):
            stats["proxy_ok"] += 1
        elif WASTE.search(host):
            stats["waste"] += 1
            hosts[f"{host}|{app}"] += 1
        else:
            stats["suspect"] += 1
            hosts[f"{host}|{app}"] += 1

    print("=== sidecar 日志分析 ===")
    print("file:", SIDECAR)
    print("connections:", stats["conns"])
    print("direct:", stats["direct"])
    print("proxy (ok whitelist):", stats["proxy_ok"])
    print("proxy WASTE (应直连):", stats["waste"])
    print("proxy SUSPECT (不在白名单):", stats["suspect"])
    print("Update padding failed 次数:", padding, "(协议填充警告，一般可忽略，不占业务逻辑)")
    print("--- top waste/suspect ---")
    for k, v in sorted(hosts.items(), key=lambda x: -x[1])[:25]:
        print(f"  {v:4d}  {k}")


def explain_logs() -> None:
    print(
        """
=== Clash Verge 日志分别记什么 ===

1) logs/latest.log          → 仅 UI：启动、托盘、配置校验、系统代理开关
2) logs/sidecar/*.log       → 内核 mihomo：真正有用！
     - Start initial provider …     代理组初始化
     - [TCP]/[UDP] app --> host match 规则 using 出站   ← 每条连接路由
     - [Update padding failed] id   ← Hysteria2/Mieru 等协议的流量填充/混淆失败
                                       哈希是连接 id，不是域名；通常可忽略，不代表走错代理
3) logs/service/*.log       → 安装为系统服务时的服务日志（你当前 sidecar 模式基本不用）

没有单独的「流量字节明细日志」；字节数在 API /connections 或 UI 流量图。
监控脚本靠 tail sidecar 的 [TCP] 行判断有没有浪费节点流量。
"""
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="分析当前日志后退出")
    ap.add_argument("--auto-fix", action="store_true", help="浪费流量域名自动加 DIRECT")
    ap.add_argument("--explain", action="store_true", help="解释日志含义")
    ap.add_argument("--interval", type=float, default=2.0, help="轮询秒")
    ap.add_argument("--drift-every", type=int, default=60, help="每 N 秒检查配置是否被冲掉")
    args = ap.parse_args()

    if args.explain:
        explain_logs()
        return 0

    if args.once:
        explain_logs()
        summarize_sidecar_once()
        drift = check_config_drift()
        print("config drift (省流量被冲掉):", drift)
        return 0

    log(f"monitor start auto_fix={args.auto_fix} sidecar={SIDECAR}")
    st = load_state()
    stats = defaultdict(int)
    stats["hosts"] = defaultdict(int)
    last_drift = 0.0
    last_summary = 0.0

    while True:
        try:
            if not Path(os.environ.get("SystemRoot", r"C:\Windows")).exists():
                pass
            # clash 没开就闲等
            running = (
                subprocess.run(
                    ["tasklist", "/FI", "IMAGENAME eq verge-mihomo.exe"],
                    capture_output=True,
                    text=True,
                ).stdout.find("verge-mihomo.exe")
                >= 0
            )
            if not running:
                time.sleep(5)
                continue

            now = time.time()
            if now - last_drift >= args.drift_every:
                last_drift = now
                if check_config_drift():
                    run_apply()

            for line in read_new_lines(st):
                parse_and_handle(line, args.auto_fix, stats, st)

            if now - last_summary >= 120:
                last_summary = now
                log(
                    f"stats conns={stats['conns']} direct={stats['direct']} "
                    f"proxy_ok={stats['proxy_ok']} waste={stats['waste']} "
                    f"suspect={stats['suspect']} padding={stats['padding']}"
                )
                save_state(st)

            save_state(st)
            time.sleep(args.interval)
        except KeyboardInterrupt:
            log("monitor stop")
            save_state(st)
            return 0
        except Exception as e:
            log(f"error: {e}")
            time.sleep(5)


if __name__ == "__main__":
    sys.exit(main())
