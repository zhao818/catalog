---
name: pitfall-recorder
description: Automatically generate pitfall memories when the same error reaches 4 occurrences. Triggered by error-tracker THRESHOLD_REACHED signals, MEMORIZE ME status, or when user mentions "踩坑", "error tracker", "生成踩坑记忆", "记录这个错误", "又踩坑了". Reads error-tracking.json, generates structured pitfall .md files in ~/claude-memory/pitfalls/, updates TRIGGERS.md and MEMORY.md, commits and pushes.
---

# Pitfall Recorder — 踩坑记忆自动生成器

## 触发条件

以下任一条件满足时自动执行：
- Shell 输出中出现 `ERROR_THRESHOLD_REACHED` 或 `MEMORIZE ME` 或 `🔴 MEMORIZE`
- `error-tracker.py check` 返回 `"ready"` 非空
- SessionStart hook 输出中 error-tracker 报告有 ready 错误
- 用户说"踩坑"/"error tracker"/"生成踩坑记忆"/"记录这个错误"/"又踩坑了"

## 执行流程

### Step 1: 读取待处理错误

```bash
python ~/.claude/skill-automation/error-tracker.py check
```

输出 JSON 格式，`ready` 数组中每个条目包含：
- `signature`: 错误标识符
- `slug`: 文件友好名
- `context`: 发生场景
- `failed_approach`: 失败的方式
- `fix_used`: 有效的修复
- `notes`: 补充说明
- `count`: 出现次数
- `first_seen`/`last_seen`: 时间戳

### Step 2: 为每个 ready 错误生成踩坑记忆

对 `ready` 数组中的每个条目，生成 `~/claude-memory/pitfalls/<slug>.md`：

```markdown
---
title: "<一句话标题>"
category: pitfalls
tags: ["<相关技术标签>"]
symptom: "<用户看到的现象>"
root_cause: "<真正的原因>"
fix: "<具体怎么修的>"
avoid: "<下次怎么避免>"
date: <当前日期>
---

## 症状
> 你看到什么？

<描述具体现象，带代码示例>

## 根因
> 真正的原因是什么？

<解释为什么失败的方式行不通>

## 修复
> 具体怎么修的？

```<language>
# ❌ 错误——<失败方式>
<failed_approach 代码>

# ✅ 正确——<修复方式>
<fix_used 代码>
```

## 怎么避免
> 下次怎么不踩？

- <具体预防措施>
- <铁律/规则>
```

### Step 3: 更新 TRIGGERS.md

在 `## 踩坑预警` 表格中添加路由：

```markdown
| <触发信号> | [[<slug>]] — <简述> |
```

触发信号从 `context` 和 `failed_approach` 中提取关键词。

### Step 4: 更新 MEMORY.md

在 `## 踩坑（结构化）` 部分添加索引条目：

```markdown
- [<标题>](pitfalls/<slug>.md) — <一句话描述>
```

### Step 5: 标记完成 + 提交

```bash
python ~/.claude/skill-automation/error-tracker.py converted <signature> pitfalls/<slug>.md
cd ~/claude-memory
git add -A
git commit -m "auto: pitfall memory <slug>"
git push
```

## 铁律

- **一个错误一个文件** — 不把多个错误合并
- **必须含代码示例** — 失败 vs 修复 对比
- **标签要具体** — 技术栈 + 平台 + 场景
- **触发信号要可匹配** — 下次遇到相同上下文时 TRIGGERS.md 能命中
- **不重复** — 生成前先检查 pitfalls/ 目录是否已有同类文件，有则升级不新建
