# -*- coding: utf-8 -*-
"""Clash Verge 省流量一键应用。

用法:
  python apply.py              # 应用全部优化并重启 Verge
  python apply.py --no-restart # 只改配置不重启
  python apply.py --status     # 只检查当前状态
  python apply.py --add domain.com  # 追加必须走代理的域名关键词
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

BASE = Path(os.environ.get("APPDATA", "")) / "io.github.clash-verge-rev.clash-verge-rev"
VERGE = BASE / "verge.yaml"
RULES = BASE / "profiles" / "rii4I6SoQvd4.yaml"
SCRIPT = BASE / "profiles" / "sSQecjLX98hZ.js"
PAC_FILE = BASE / "proxy-save.pac"
CLASH_EXE = Path(r"H:\Clash Verge\clash-verge.exe")

BYPASS = (
    "localhost;127.*;10.*;192.168.*;172.16.*;172.17.*;172.18.*;172.19.*;"
    "172.20.*;172.21.*;172.22.*;172.23.*;172.24.*;172.25.*;172.26.*;172.27.*;"
    "172.28.*;172.29.*;172.30.*;172.31.*;<local>;*.cn;"
    "*.baidu.com;*.bdstatic.com;*.qq.com;*.gtimg.com;*.tencent.com;"
    "*.taobao.com;*.tmall.com;*.aliyun.com;*.alicdn.com;*.alipay.com;*.alibaba.com;"
    "*.bilibili.com;*.hdslb.com;*.douyin.com;*.bytedance.com;*.zhihu.com;*.zhimg.com;"
    "*.jd.com;*.360buyimg.com;*.163.com;*.126.net;*.weibo.com;*.xiaohongshu.com;"
    "*.mi.com;*.xiaomi.com;*.csdn.net;*.gitee.com;"
    "*.microsoft.com;*.microsoftonline.com;*.office.com;*.office365.com;*.live.com;"
    "*.windows.com;*.windows.net;*.windowsupdate.com;*.msedge.net;*.msn.com;"
    "*.apple.com;*.icloud.com;*.cdn-apple.com;*.mzstatic.com;"
    "*.steamserver.net;*.cm.steampowered.com;*.epicgames.com;"
    "*.akamaized.net;*.cloudfront.net;*.fastly.net;*.adobe.com;"
    "*.myqcloud.com;*.qcloud.com;*.byteimg.com;*.snssdk.com;*.pstatp.com;"
    "*.feishu.cn;*.dingtalk.com"
)

PAC_JS = r'''function FindProxyForURL(url, host) {
  if (!host) return "DIRECT";
  host = host.toLowerCase();
  if (isPlainHostName(host) || host === "localhost" || host === "127.0.0.1" ||
      shExpMatch(host, "127.*") || shExpMatch(host, "10.*") || shExpMatch(host, "192.168.*") ||
      shExpMatch(host, "172.16.*") || shExpMatch(host, "172.17.*") || shExpMatch(host, "172.18.*") ||
      shExpMatch(host, "172.19.*") || shExpMatch(host, "172.2*.*") || shExpMatch(host, "172.30.*") ||
      shExpMatch(host, "172.31.*") || shExpMatch(host, "*.local") || shExpMatch(host, "*.lan") ||
      shExpMatch(host, "*.cn")) {
    return "DIRECT";
  }
  if (/(baidu|bdstatic|qq\.com|gtimg|tencent|weixin|taobao|tmall|aliyun|alicdn|alipay|alibaba|bilibili|hdslb|douyin|bytedance|zhihu|zhimg|jd\.com|360buyimg|163\.com|126\.net|weibo|xiaohongshu|xhscdn|mi\.com|xiaomi|huawei|csdn|gitee|microsoft|office|live\.com|windows\.com|windows\.net|windowsupdate|msedge|msn\.com|apple\.com|icloud|cdn-apple|mzstatic|steamserver|steampowered|epicgames|akamai|cloudfront|fastly|adobe|amazon|amazonaws|cloudflare|byteimg|snssdk|pstatp|feishu|dingtalk)/i.test(host)) {
    return "DIRECT";
  }
  if (host.indexOf("google")!==-1||host.indexOf("youtube")!==-1||host.indexOf("youtu.be")!==-1||
      host.indexOf("gstatic")!==-1||host.indexOf("googleapis")!==-1||host.indexOf("gmail")!==-1||
      host.indexOf("github")!==-1||host.indexOf("npmjs")!==-1||host.indexOf("openai")!==-1||
      host.indexOf("chatgpt")!==-1||host.indexOf("anthropic")!==-1||host.indexOf("claude")!==-1||
      host.indexOf("grok")!==-1||host==="x.ai"||host.indexOf(".x.ai")!==-1||
      host.indexOf("twitter")!==-1||host==="x.com"||host.indexOf(".x.com")!==-1||host.indexOf("twimg")!==-1||
      host.indexOf("facebook")!==-1||host.indexOf("fbcdn")!==-1||host.indexOf("instagram")!==-1||
      host.indexOf("whatsapp")!==-1||host.indexOf("telegram")!==-1||host==="t.me"||host.indexOf("telegra.ph")!==-1||
      host.indexOf("discord")!==-1||host.indexOf("reddit")!==-1||host.indexOf("wikipedia")!==-1||
      host.indexOf("wikimedia")!==-1||host.indexOf("dropbox")!==-1||host.indexOf("pixiv")!==-1||
      host.indexOf("twitch")!==-1||host.indexOf("notion.")!==-1||host.indexOf("spotify")!==-1||
      host.indexOf("stackoverflow")!==-1||host.indexOf("v2ex")!==-1||host.indexOf("steamcommunity")!==-1||
      host.indexOf("medium.com")!==-1||host.indexOf("blogspot")!==-1||host.indexOf("ggpht")!==-1||
      host.indexOf("chromium")!==-1) {
    return "PROXY 127.0.0.1:%mixed-port%; SOCKS5 127.0.0.1:%mixed-port%; DIRECT";
  }
  return "DIRECT";
}
'''

SCRIPT_JS = r'''// 省流量脚本：仅「被墙/刚需」走代理，其余全部直连
// 由 /省流量 技能自动维护，勿手改丢失后可 rerun apply.py

function main(config, profileName) {
  var MUST_PROXY = [
    "google", "gmail", "gstatic", "youtube", "youtu.be", "ggpht",
    "gvt0", "gvt1", "gvt2", "googleapis", "blogspot", "recaptcha",
    "g.co", "goo.gl", "abc.xyz", "chrome", "chromium",
    "github", "git.io", "githubusercontent", "githubassets", "ghcr.io",
    "npmjs", "pypi.org", "pythonhosted",
    "openai", "chatgpt", "anthropic", "claude", "x.ai", "grok",
    "oaistatic", "oaiusercontent", "sora.com",
    "copilot.microsoft", "sydney.bing", "edgeservices.bing", "bing-shopping",
    "twitter", "twimg", "x.com", "facebook", "fbcdn", "fb.me",
    "instagram", "whatsapp", "telegram", "t.me", "telegra.ph", "tdesktop",
    "signal.org", "whispersystems",
    "wikipedia", "wikimedia", "wikiwand", "reddit", "discord",
    "dropbox", "pixiv", "twitch", "medium.com", "nytimes", "nyt.com",
    "pinterest", "tumblr", "flickr", "v2ex", "stackoverflow",
    "stackexchange", "steamcommunity", "notion.so", "notion.com",
    "spotify", "bbc", "line-apps", "binance", "okx.com",
    "ipleak", "browserleaks", "dnsleak", "whoer.net", "surfshark",
    "developer.apple.com", "testflight.apple.com"
  ];

  function shouldProxy(payload) {
    var d = String(payload || "").toLowerCase();
    for (var i = 0; i < MUST_PROXY.length; i++) {
      if (d.indexOf(MUST_PROXY[i].toLowerCase()) !== -1) return true;
    }
    return false;
  }

  function isProxyTarget(target) {
    if (!target) return false;
    if (target.indexOf("狗狗加速") !== -1) return true;
    if (target.indexOf("ChatGPT") !== -1) return true;
    if (target.indexOf("自动选择") !== -1) return true;
    if (target.indexOf("故障转移") !== -1) return true;
    if (target === "hy2" || target === "M" || target === "AnyTLS") return true;
    return false;
  }

  var rules = config.rules || [];
  var out = [];
  var seen = {};

  var ensure = [
    "DOMAIN-SUFFIX,x.ai,狗狗加速.com",
    "DOMAIN-SUFFIX,grok.com,狗狗加速.com",
    "DOMAIN-SUFFIX,anthropic.com,🔥ChatGPT",
    "DOMAIN-SUFFIX,claude.ai,🔥ChatGPT",
    "DOMAIN-SUFFIX,googleapis.com,狗狗加速.com",
    "DOMAIN-SUFFIX,gstatic.com,狗狗加速.com",
    "DOMAIN-SUFFIX,windows.com,DIRECT",
    "DOMAIN-SUFFIX,windows.net,DIRECT",
    "DOMAIN-SUFFIX,windowsupdate.com,DIRECT",
    "DOMAIN-SUFFIX,microsoft.com,DIRECT",
    "DOMAIN-SUFFIX,microsoftonline.com,DIRECT",
    "DOMAIN-SUFFIX,office.com,DIRECT",
    "DOMAIN-SUFFIX,office365.com,DIRECT",
    "DOMAIN-SUFFIX,live.com,DIRECT",
    "DOMAIN-SUFFIX,live.net,DIRECT",
    "DOMAIN-SUFFIX,msn.com,DIRECT",
    "DOMAIN-SUFFIX,msedge.net,DIRECT",
    "DOMAIN-SUFFIX,sfx.ms,DIRECT",
    "DOMAIN-SUFFIX,akamaized.net,DIRECT",
    "DOMAIN-SUFFIX,akamaihd.net,DIRECT",
    "DOMAIN-SUFFIX,akamai.net,DIRECT",
    "DOMAIN-SUFFIX,cloudfront.net,DIRECT",
    "DOMAIN-SUFFIX,fastly.net,DIRECT",
    "DOMAIN-SUFFIX,fastlylb.net,DIRECT",
    "DOMAIN-SUFFIX,edgecastcdn.net,DIRECT",
    "DOMAIN-SUFFIX,cachefly.net,DIRECT",
    "DOMAIN-SUFFIX,adobe.com,DIRECT",
    "DOMAIN-SUFFIX,adobe.io,DIRECT",
    "DOMAIN-SUFFIX,adobelogin.com,DIRECT",
    "DOMAIN-SUFFIX,aspnetcdn.com,DIRECT",
    "DOMAIN-SUFFIX,azurewebsites.net,DIRECT",
    "DOMAIN-SUFFIX,onedrive.com,DIRECT",
    "DOMAIN-SUFFIX,sharepoint.com,DIRECT",
    "DOMAIN-KEYWORD,amazon,DIRECT",
    "DOMAIN-SUFFIX,cloudflare.com,DIRECT",
    "DOMAIN-SUFFIX,cloudflare-dns.com,DIRECT"
  ];

  for (var e = 0; e < ensure.length; e++) {
    out.push(ensure[e]);
    seen[ensure[e]] = true;
  }

  for (var i = 0; i < rules.length; i++) {
    var rule = rules[i];
    if (typeof rule !== "string") {
      out.push(rule);
      continue;
    }
    if (rule.indexOf("MATCH,") === 0) continue;
    if (seen[rule]) continue;

    var noResolve = rule.indexOf(",no-resolve") !== -1;
    var clean = rule.replace(",no-resolve", "");
    var parts = clean.split(",");
    if (parts.length < 3) {
      out.push(rule);
      continue;
    }

    var type = parts[0];
    var payload = parts[1];
    var target = parts[2];

    if (target === "DIRECT" || target === "REJECT") {
      out.push(rule);
      continue;
    }

    if (isProxyTarget(target)) {
      if (type.indexOf("IP-CIDR") === 0) {
        out.push(rule);
        continue;
      }
      if (shouldProxy(payload)) {
        out.push(rule);
      } else {
        var nr = type + "," + payload + ",DIRECT";
        if (noResolve) nr += ",no-resolve";
        out.push(nr);
      }
      continue;
    }

    out.push(rule);
  }

  out.push("MATCH,DIRECT");
  config.rules = out;
  config.mode = "rule";
  return config;
}
'''

RULES_YAML = """# Rules 增强：与脚本配合（/省流量 自动维护）
prepend:
  - DOMAIN-SUFFIX,x.ai,狗狗加速.com
  - DOMAIN-SUFFIX,grok.com,狗狗加速.com
  - DOMAIN-SUFFIX,windows.com,DIRECT
  - DOMAIN-SUFFIX,windows.net,DIRECT
  - DOMAIN-SUFFIX,windowsupdate.com,DIRECT
  - DOMAIN-SUFFIX,akamaized.net,DIRECT
  - DOMAIN-SUFFIX,cloudfront.net,DIRECT
  - DOMAIN-SUFFIX,fastly.net,DIRECT
  - DOMAIN-SUFFIX,adobe.com,DIRECT
  - DOMAIN-KEYWORD,amazon,DIRECT
append:
  - MATCH,DIRECT
delete:
  - 'MATCH,狗狗加速.com'
"""


def status() -> int:
    print("BASE:", BASE)
    print("exists:", BASE.exists())
    if not VERGE.exists():
        print("verge.yaml missing")
        return 1
    t = VERGE.read_text(encoding="utf-8")
    print("enable_system_proxy:", bool(re.search(r"^enable_system_proxy:\s*true", t, re.M)))
    print("proxy_auto_config:", bool(re.search(r"^proxy_auto_config:\s*true", t, re.M)))
    print("bypass *.cn:", "*.cn" in t)
    print("pac default DIRECT:", t.count('return "DIRECT"'))
    print("script exists:", SCRIPT.exists())
    print("rules enhancer exists:", RULES.exists())
    # registry
    try:
        import winreg

        k = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
        )
        try:
            ac = winreg.QueryValueEx(k, "AutoConfigURL")[0]
        except FileNotFoundError:
            ac = ""
        try:
            pe = winreg.QueryValueEx(k, "ProxyEnable")[0]
        except FileNotFoundError:
            pe = 0
        print("AutoConfigURL:", ac)
        print("ProxyEnable:", pe)
    except Exception as e:
        print("reg read fail:", e)
    return 0


def patch_verge() -> None:
    t = VERGE.read_text(encoding="utf-8")
    t = re.sub(r"^use_default_bypass:.*$", "use_default_bypass: false", t, count=1, flags=re.M)
    t = re.sub(r"^system_proxy_bypass:.*$", "system_proxy_bypass: " + BYPASS, t, count=1, flags=re.M)
    t = re.sub(r"^proxy_auto_config:.*$", "proxy_auto_config: true", t, count=1, flags=re.M)
    t = re.sub(r"^enable_system_proxy:.*$", "enable_system_proxy: true", t, count=1, flags=re.M)
    t = re.sub(r"^enable_tun_mode:.*$", "enable_tun_mode: false", t, count=1, flags=re.M)

    pac_block = "pac_file_content: |\n" + "".join("  " + ln + "\n" for ln in PAC_JS.splitlines()) + "\n"
    t2 = re.sub(r"pac_file_content: \|.*?(?=^proxy_host:)", pac_block, t, count=1, flags=re.M | re.S)
    if t2 == t:
        raise RuntimeError("pac_file_content replace failed — verge.yaml 结构变了？")
    VERGE.write_text(t2, encoding="utf-8")
    PAC_FILE.write_text(PAC_JS.replace("%mixed-port%", "7897"), encoding="utf-8")
    print("patched verge.yaml + proxy-save.pac")


def patch_profile_enhancers() -> None:
    SCRIPT.parent.mkdir(parents=True, exist_ok=True)
    SCRIPT.write_text(SCRIPT_JS, encoding="utf-8")
    RULES.write_text(RULES_YAML, encoding="utf-8")
    print("patched script + rules enhancer:", SCRIPT.name, RULES.name)


def stop_verge() -> None:
    for name in ("clash-verge", "verge-mihomo"):
        subprocess.run(
            ["taskkill", "/F", "/IM", f"{name}.exe"],
            capture_output=True,
            text=True,
        )
    time.sleep(1.5)
    print("stopped clash-verge / verge-mihomo")


def start_verge() -> None:
    exe = CLASH_EXE if CLASH_EXE.exists() else None
    if not exe:
        # try from running path discovery
        print("WARN: 未找到 H:\\Clash Verge\\clash-verge.exe，请手动启动")
        return
    subprocess.Popen([str(exe)], cwd=str(exe.parent))
    time.sleep(3)
    print("started", exe)


def add_must_proxy(keyword: str) -> None:
    """把关键词塞进 SCRIPT 的 MUST_PROXY 列表（运行中文件）。"""
    if not SCRIPT.exists():
        patch_profile_enhancers()
    t = SCRIPT.read_text(encoding="utf-8")
    kw = keyword.strip().lower()
    if f'"{kw}"' in t:
        print("already in MUST_PROXY:", kw)
        return
    t2 = t.replace(
        '    "developer.apple.com", "testflight.apple.com"\n  ];',
        f'    "developer.apple.com", "testflight.apple.com",\n    "{kw}"\n  ];',
        1,
    )
    if t2 == t:
        # fallback insert after MUST_PROXY = [
        t2 = re.sub(
            r"(var MUST_PROXY = \[\n)",
            rf'\1    "{kw}",\n',
            t,
            count=1,
        )
    SCRIPT.write_text(t2, encoding="utf-8")
    # also patch PAC host checks
    if VERGE.exists():
        v = VERGE.read_text(encoding="utf-8")
        needle = 'host.indexOf("chromium")!==-1) {'
        insert = f'host.indexOf("chromium")!==-1||\n        host.indexOf("{kw}")!==-1) {{'
        if needle in v and f'indexOf("{kw}")' not in v:
            VERGE.write_text(v.replace(needle, insert, 1), encoding="utf-8")
    print("added must-proxy:", kw)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-restart", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--add", metavar="DOMAIN_KW", help="追加必须走代理的关键词")
    args = ap.parse_args()

    if not BASE.exists():
        print("ERROR: Clash Verge 配置目录不存在:", BASE)
        return 1

    if args.status:
        return status()

    if args.add:
        add_must_proxy(args.add)
        if not args.no_restart:
            stop_verge()
            start_verge()
        return status()

    print("=== applying clash save-traffic ===")
    if not args.no_restart:
        stop_verge()
    patch_verge()
    patch_profile_enhancers()
    if not args.no_restart:
        start_verge()
    print("=== done ===")
    return status()


if __name__ == "__main__":
    sys.exit(main())
