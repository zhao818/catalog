---
name: audit
description: 审计五件套 — 项目质量审计全流程。触发场景：用户说"审计"、"审计一下"、"跑审计"、"五件套"、"代码审计"、"质量检查"、"检查项目"。五步骤：①规则脚本审计→②LangGraph审计→③代码审查→④CrewAI审计→⑤统计审计。默认只跑①（方向一），可按需扩展。
---

# 审计五件套

项目收尾标准流程的第一步，确保代码和内容质量。

## 五步骤

| 步骤 | 名称 | 说明 |
|------|------|------|
| ① | 规则脚本审计 | 检查规则/脚本是否符合规范 |
| ② | LangGraph 审计 | 状态图/流程审计 |
| ③ | 代码审查 | 代码质量和安全检查 |
| ④ | CrewAI 审计 | 多智能体协作审计 |
| ⑤ | 统计审计 | 数据统计和趋势分析 |

## 运行方式

默认只跑步骤①（最常用）：

> 审计方向一：规则脚本审计

完整五件套：

> 审计完整五件套：①→②→③→④→⑤

## 详细文档

- 完整流程: `~/claude-memory/global/workflows/audit-four-piece.md`
- 触发规则: `~/claude-memory/global/workflows/audit-four-piece-trigger.md`
- 数据规范: `~/claude-memory/global/workflows/audit-four-piece-data.md`

## 项目收尾三件事

1. 审计五件套 ✓（本技能）
2. 经验存仓库 → 写入 ~/claude-memory/
3. 写成文章发布 → 提炼原则→品牌排版→公众号+博客
