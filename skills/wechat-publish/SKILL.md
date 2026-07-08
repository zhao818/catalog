---
name: wechat-publish
description: 公众号文章一键生成+发布。DeepSeek搜索→AI起草(JSON格式)→V4模板渲染→草稿推送→内容登记。脚本: publish_one.py。触发: 发文、发文章、发布、推公众号、写一篇、运营、开始运营。任何时候用户要生成或发布公众号文章，必须用此技能。
---

# 公众号文章生产管线

## 一键运行

```powershell
cd $env:USERPROFILE\world-corner-blog\scripts
python publish_one.py              # AI自动出题+发布
python publish_one.py "选题标题"    # 手动指定选题
```

## 管线流程

```
[0/5] AI选题 → [1/5] DeepSeek搜索 → [2/5] JSON起草 → [3/5] 公众号推送 → [4/5] 内容登记
```

## 技术实现

| 组件 | 文件 | 备注 |
|------|------|------|
| 搜索起草 | `publish_one.py` (一站式) | V2: JSON解析增强 + RegistryManager登记 |
| DeepSeek | `deepseek_search.py` | Playwright+storage_state |
| HTML模板 | `platforms/base.py` | V4-Final 6区块 (md_to_html) |
| 公众号API | `platforms/wechat.py` | WechatPlatform |
| 内容库 | `content_registry.json` | 统一走 RegistryManager，禁止直接 json.dump |

## V2 修复 (2026-06-29)

1. **JSON解析增强** — 更多健壮的代码块剥离 + 最外层{}提取。解析失败时自动 `\n` → 真正换行
2. **登记走正门** — Step 4 改用 `RegistryManager.add_piece()` + `update_platform()`，格式统一 + 自动去重
3. **pipeline_dag.py 已删除** — 功能由本脚本 + `~/world-corner-blog/scripts/publish.py`(多平台分发) 覆盖

## 品牌约束 (LOCKED)

- 笔名: 美好需要创造 | 定位: AI提效实战派
- 品牌色: #1a1a2e深海蓝 + #c8a03c暖金
- 标题<=9字, 摘要<=17字
- 结构: ##壹贰叁章节 + ✦金句 + SCQA
- appID: wx331b651c8159fdcb

## 发布后

草稿推送到公众号后台后, 需手动登录后台点「发布」(账户无自动发布权限)。

## 监控面板

| 面板 | 地址 | 脚本 |
|------|------|------|
| 内容分发 | http://127.0.0.1:5000 | `content_dashboard.py serve` |
| Token监控 | http://127.0.0.1:8790 | `token-meter-dashboard.py` |
| API代理 | 127.0.0.1:8789 | `token-meter.py` |

## 其他脚本

| 脚本 | 用途 |
|------|------|
| `publish.py article.md` | 多平台分发（掘金/知乎/即刻/腾讯云/爱发电等）— 位于 `~/world-corner-blog/scripts/` |
| `yuanbao_pipeline.py` | [备用] 研究+情报+起草 |
