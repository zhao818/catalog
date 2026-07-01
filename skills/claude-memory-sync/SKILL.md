---
description: 让 Reasonix 读写 Claude/Codex 共享的 Hermes 记忆仓库——启动时加载 TRIGGERS/用户偏好/崩溃恢复/场景文件，结束时 git pull+push 同步
---
# Claude Memory 共享技能（Reasonix 版）

> 让 Reasonix 读写 Claude/Codex 共享的 Hermes 记忆仓库 `~/claude-memory/`。

## 启动时（每次会话必须执行）

1. 读取 `~/claude-memory/TRIGGERS.md` → 根据当前任务关键词匹配场景路由
2. 读取 `~/claude-memory/people/user-profile.md` → 用户偏好
3. 读取 `~/claude-memory/session-journal.md` → 检查是否有崩溃恢复
4. 加载 TRIGGERS 匹配到的所有场景文件

## 工作中

- 使用工具/工作流前 → 先查 `~/claude-memory/global/tools/` 和 `~/claude-memory/global/workflows/`
- 遇到报错 → 先查 `~/claude-memory/pitfalls/`
- 学到新东西 → 主动写入 `~/claude-memory/`，遵循 `FILING-RULES.md`
- 写入后更新 `TRIGGERS.md` 和 `MEMORY.md`

## 结束时

```powershell
git -C ~/claude-memory pull --rebase; git -C ~/claude-memory add -A; git -C ~/claude-memory diff --cached --quiet; if ($LASTEXITCODE -ne 0) { git -C ~/claude-memory commit -m "auto: memory sync from Reasonix"; git -C ~/claude-memory push }
```

## 关键文件速查

| 需要什么 | 路径 |
|----------|------|
| 场景路由 | `~/claude-memory/TRIGGERS.md` |
| 全局索引 | `~/claude-memory/MEMORY.md` |
| 用户偏好 | `~/claude-memory/people/user-profile.md` |
| 归档规则 | `~/claude-memory/FILING-RULES.md` |
| 崩溃恢复 | `~/claude-memory/session-journal.md` |
