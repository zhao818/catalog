---
name: catalog
description: 资产目录系统 — 扫描所有项目/技能/脚本，LLM 提取元数据，Web 卡片界面展示。触发：资产目录、编目、扫描资产、更新目录。
---

# 资产目录系统

> 用户说"更新目录""扫描资产""查看目录""编目"时，执行对应操作。

## 统一入口

```bash
cd catalog/
python catalog.py scan      # 全量扫描 → assets.json
python catalog.py serve     # 启动 Web 界面
python catalog.py watch     # 持续监控
python catalog.py status    # 查看统计
```

## 何时做什么

| 用户说 | 执行 |
|--------|------|
| 更新目录 / 扫描资产 / 编目 | `python catalog.py scan` |
| 查看目录 / 打开目录 / 资产面板 | `python catalog.py serve` 然后告诉用户浏览器打开 `http://localhost:8080/web/index.html` |
| **搜索现有代码 / 有没有类似的 / 查一下** | **`python catalog.py search "关键词"` — 写新代码前必须先检索！** |
| 资产状态 | `python catalog.py status` |

## 扫描源配置

`catalog/config.yaml` 控制扫描哪些目录。新增项目/技能/脚本目录时更新此文件。

## Web 界面功能

- 卡片按项目/标签自动分组
- 悬停高亮关联资产（共享标签）
- 搜索、按类型/状态过滤
- 点击展开详情面板（20+ 字段）
- 关联资产推荐
- 一键复制路径
- 盘符标识 + GitHub 外部搜索，复用优先

## 注意事项

- 项目文件已通过 symlink 迁移到 H: 盘，scanner 通过 C: 路径透明访问
- LLM 提取需要 `OPENAI_API_KEY` 或 DeepSeek API Key 环境变量
- 扫描结果写入 `catalog/assets.json`，Web UI 自动读取
