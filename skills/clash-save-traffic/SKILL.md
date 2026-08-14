---
name: clash-save-traffic
description: Clash Verge 省流量优化。USE FOR: /省流量、clash 流量太快、系统代理狂跑流量、订阅流量不够、PAC 白名单、分析 sidecar 日志、监控直连、开机自启监控、只让 Google GitHub ChatGPT Grok 走代理、windows 更新走代理、狗狗加速费流量。DO NOT USE FOR: DeepSeek 本地代理(/代理)、一般编程代理设置。
---

# Clash Verge 省流量

把「国外域名默认走代理」改成「仅被墙/刚需走代理」，避免系统代理一开就狂吃订阅流量。

## 斜杠入口 `/省流量`

**无参数时必须先问用户选哪一块**（Question 工具，可多选）：

1. 全部走一遍（应用+分析+自启）
2. 只应用配置
3. 只分析日志（哪些该直连）
4. 开后台监控（可 auto-fix）
5. 装开机自启
6. 只看状态
7. 加代理域名

有参数则直接跑，见 `commands/省流量.md`。

## 脚本目录

```text
~/.config/opencode/skills/clash-save-traffic/scripts/
  apply.py                 # 应用 PAC+规则
  monitor.py               # 分析/监控 sidecar 日志
  install-autostart.ps1    # 开机自启监控
```

## 一键执行

```powershell
$s = "$env:USERPROFILE\.config\opencode\skills\clash-save-traffic\scripts"
python "$s\apply.py"                 # 应用
python "$s\apply.py" --status        # 状态
python "$s\apply.py" --add notion    # 加代理词
python "$s\monitor.py" --once        # 分析当前日志
python "$s\monitor.py" --auto-fix  # 后台监控+自动直连浪费域名
powershell -ExecutionPolicy Bypass -File "$s\install-autostart.ps1" -AutoFix
```

`apply.py` 会：

1. 停 Clash Verge（避免内存覆盖配置）
2. 写 `verge.yaml`：`proxy_auto_config: true` + PAC 白名单 + 系统 bypass（`*.cn` 等）
3. 写 Script 增强器 `profiles/sSQecjLX98hZ.js`：非刚需规则改 DIRECT，`MATCH,DIRECT`
4. 写 Rules 增强器 `profiles/rii4I6SoQvd4.yaml`
5. 重启 Clash Verge

`monitor.py` 会读 `logs/sidecar/sidecar_latest.log` 的 `[TCP] app --> host using 出站`，分类：

- **proxy_ok**：白名单（Google 等）走节点
- **waste**：应直连却走了节点（Windows/国内/CDN）
- **suspect**：不在名单，需人工看
- `Update padding failed`：协议填充警告，忽略

## 路径

| 项 | 路径 |
|----|------|
| 配置根 | `%APPDATA%\io.github.clash-verge-rev.clash-verge-rev\` |
| UI 设置 | `verge.yaml` |
| 脚本增强 | `profiles\sSQecjLX98hZ.js`（需挂在当前订阅 option.script） |
| 规则增强 | `profiles\rii4I6SoQvd4.yaml`（需挂在 option.rules） |
| 程序 | `H:\Clash Verge\clash-verge.exe` |

## 三层防护（缺一不可）

1. **PAC 白名单**（系统级）：只有 Google/GitHub/AI/社媒等进 `127.0.0.1:7897`，其余不进 Clash  
2. **system_proxy_bypass**：`*.cn`、微软/苹果/国内大站/CDN 系统旁路  
3. **规则脚本**：即使进了 Clash，非刚需也 `DIRECT`，默认 `MATCH,DIRECT`（不再 `MATCH,订阅组`）

## 仍走代理（白名单）

Google / YouTube / GitHub / npm / ChatGPT / Claude / Grok(x.ai) / Twitter / Telegram / Discord / Reddit / Wikipedia / Spotify 等。

## 验证

| 访问 | 预期 |
|------|------|
| 百度/B站/Windows 更新 | 连接列表几乎没有或 DIRECT |
| Google/GitHub/Grok | 走节点 |

查 PAC 是否生效：

```powershell
(Invoke-WebRequest http://127.0.0.1:33331/commands/pac -UseBasicParsing).Content
# 应看到 return "DIRECT" 为默认，而不是全部 PROXY
```

注册表：

```powershell
Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings' |
  Select ProxyEnable, AutoConfigURL, ProxyOverride
# AutoConfigURL 应含 127.0.0.1:33331/commands/pac
```

## 故障

| 现象 | 处理 |
|------|------|
| 又开始狂跑流量 | 再跑一次 `apply.py`（订阅更新/UI 改设置会冲掉） |
| 某站该代理却直连 | `apply.py --add <关键词>` 后重启 |
| 某站不该代理却走了 | 把域名加入 PAC 直连段 + SCRIPT 的 DIRECT ensure |
| 脚本增强没挂上 | 查 `profiles.yaml` 当前订阅 `option.script` / `option.rules` |
| 改完被冲掉 | 必须先停进程再写文件（脚本已做） |

## Agent 执行约定

用户触发 `/省流量` 或描述流量狂飙时：

1. 直接跑 `apply.py`（不要只口头建议）
2. 跑 `--status` 汇报结果
3. 若用户给了新域名，用 `--add`
4. 简短回复：已应用 / PAC 是否生效 / 如何验证
