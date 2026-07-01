---
name: skill-automator
description: 技能自动封装器 — 当检测到某个脚本/管线/工作流被重复使用4次以上时自动触发。不需要用户提醒，系统自动感知高频模式并封装成技能。触发场景：tracker.py 报告 THRESHOLD_REACHED、会话启动时检测到待封装模式、用户说"自动封装"或"检查待封装"。
---

# 技能自动封装器

自动化技能生命周期管理：感知 → 追踪 → 判断 → 封装 → 登记。

## 工作流程

```
每次运行脚本/管线
  ↓
tracker.py log <name> <command>
  ↓
计数达到 4 次？
  ├─ 否 → 继续追踪
  └─ 是 → 自动触发封装
           ↓
         ① 分析脚本功能和接口
         ② 用 skill-creator 生成 SKILL.md
         ③ 写入 ~/.claude/skills/<name>/
         ④ tracker.py packaged <name> <skill_path>
```

## 判断标准

- 同一命令/脚本被调用 >= 4 次 → 封装
- 有明确的输入/输出接口
- 可以独立成一个技能
- 单次临时操作不封装
- 已有同名技能不重复封装

## 会话启动自动检查

每次会话启动时运行 `tracker.py check`，如果 `ready` 非空，立即封装。

## 追踪器命令

| 命令 | 用途 |
|------|------|
| `tracker.py log <name> <cmd>` | 记录一次调用 |
| `tracker.py check` | 检查待封装 |
| `tracker.py packaged <name> <path>` | 标记已封装 |
| `tracker.py list` | 列出所有追踪 |
| `tracker.py reset <name>` | 重置计数 |
