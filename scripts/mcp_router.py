"""
MCP Router — 多智能体 + MCP 路由层

参考 awesome-llm-apps Multi-MCP Agent Router (agent_forge.py) 模式:
- 每个 agent 有专属 system prompt + MCP server 分配
- Router 根据 query 自动路由到对应 agent
- 避免一个 agent 拥有所有工具的混乱

用户现有的 MCP 工具:
  - Composio (3210+ tools): 通用工具仓
  - GitHub MCP: 代码/PR/issue
  - Linear MCP: 项目管理
  - Playwright MCP: 浏览器自动化
  - GIMP MCP: 图像处理
  - Codex MCP: 代码生成
  - Mnemosyne MCP: 语义记忆搜索
  - MultiPost MCP: 多平台内容发布

用法:
  from mcp_router import route_query, get_agent, list_agents
  agent = get_agent(route_query("帮我审查这个PR"))
  print(agent.name)     # "代码审查员"
  print(agent.prompt)   # system prompt
  print(agent.tools)    # 建议的 MCP 工具集
"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class McpToolRef:
    """MCP 工具引用"""
    name: str
    server: str
    description: str
    composio_action_ids: list = field(default_factory=list)


@dataclass
class Agent:
    """智能体定义"""
    id: str
    name: str
    icon: str
    description: str
    system_prompt: str
    tools: list
    fallback_model: str = "deepseek-ai/deepseek-v4-pro"


# ── 六智能体定义 ─────────────────────────────────────────────

AGENTS = {
    "code_reviewer": Agent(
        id="code_reviewer",
        name="代码审查员",
        icon="🔍",
        description="审查代码质量、安全、性能",
        system_prompt=(
            "You are an expert code reviewer. "
            "Check for: logic bugs, anti-patterns, security flaws, performance issues, readability. "
            "Rate each finding Critical/High/Medium/Low. Provide fix suggestions with code. "
            "Use Composio for GitHub operations (read PRs, browse code), and GitHub MCP for details."
        ),
        tools=[
            McpToolRef("github_read_pr", "github", "读取 PR 变更"),
            McpToolRef("github_search_code", "github", "搜索代码"),
            McpToolRef("composio_code_analysis", "composio", "代码分析"),
        ],
    ),
    "content_writer": Agent(
        id="content_writer",
        name="内容创作员",
        icon="✍️",
        description="写作、排版、多平台发布",
        system_prompt=(
            "You are a content creator specializing in AI-technology writing. "
            "Style: 深海蓝(#1a1a2e)+暖金(#c8a03c), H2蓝底白字+金左边框. "
            "Author: 美好需要创造. "
            "Use MultiPost MCP for cross-platform publishing, "
            "Mnemosyne for retrieving past knowledge and pitfalls, "
            "GIMP for generating cover images."
        ),
        tools=[
            McpToolRef("multipost_publish", "multipost", "多平台发布"),
            McpToolRef("mnemosyne_search", "mnemosyne", "语义搜索记忆"),
            McpToolRef("gimp_cover", "gimp", "生成封面图"),
            McpToolRef("composio_web_search", "composio", "联网搜索资料"),
        ],
    ),
    "researcher": Agent(
        id="researcher",
        name="调研分析员",
        icon="📚",
        description="资料检索、竞品分析、文献综述",
        system_prompt=(
            "You are a research analyst. "
            "Fetch and synthesize information from multiple sources. "
            "Always cite sources. Distinguish facts from opinions. "
            "Use Composio for web research, Mnemosyne for internal knowledge."
        ),
        tools=[
            McpToolRef("composio_web_search", "composio", "网页搜索"),
            McpToolRef("composio_fetch", "composio", "抓取网页"),
            McpToolRef("mnemosyne_search", "mnemosyne", "搜索内部知识"),
        ],
    ),
    "doc_engineer": Agent(
        id="doc_engineer",
        name="文档工程师",
        icon="📐",
        description="工程文档生成、RAG 问答、知识库管理",
        system_prompt=(
            "You are an engineering document specialist. "
            "Work with structured documents, RAG pipelines, knowledge bases. "
            "Use Mnemosyne for semantic retrieval, "
            "Composio for data processing and file operations."
        ),
        tools=[
            McpToolRef("mnemosyne_search", "mnemosyne", "语义搜索"),
            McpToolRef("composio_file_ops", "composio", "文件操作"),
            McpToolRef("composio_db_query", "composio", "数据库查询"),
        ],
    ),
    "data_analyst": Agent(
        id="data_analyst",
        name="数据分析师",
        icon="📊",
        description="Excel 处理、数据审计、报表生成",
        system_prompt=(
            "You are a data analysis specialist. "
            "Process spreadsheets, audit data, generate reports. "
            "Use Composio for spreadsheet operations and data visualization."
        ),
        tools=[
            McpToolRef("composio_excel", "composio", "Excel 操作"),
            McpToolRef("composio_chart", "composio", "图表生成"),
        ],
    ),
    "planner": Agent(
        id="planner",
        name="项目经理",
        icon="🎯",
        description="任务规划、进度跟踪、工作流编排",
        system_prompt=(
            "You are a project manager. "
            "Break down complex tasks, track progress, manage workflows. "
            "Use Linear MCP for task management, GitHub for code tracking."
        ),
        tools=[
            McpToolRef("linear_issues", "linear", "项目管理"),
            McpToolRef("github_issues", "github", "Issue 跟踪"),
            McpToolRef("composio_calendar", "composio", "日程管理"),
        ],
    ),
}


# ── 路由规则 ─────────────────────────────────────────────────

ROUTING_RULES = [
    (["review", "bug", "refactor", "code quality", "pull request", "pr",
      "代码审查", "重构", "bug修复", "代码质量", "安全漏洞", "审查代码", "审查pr",
      "review代码", "review pr"], "code_reviewer"),
    (["write", "article", "publish", "post", "blog", "content", "cover",
      "writing", "写作", "文章", "发布", "排版", "封面", "公众号", "发文",
      "发一篇", "写一篇", "出文章"], "content_writer"),
    (["research", "analyze", "survey", "compare", "investigate",
      "调研", "分析", "研究", "竞品", "文献", "查资料", "搜索", "情报"], "researcher"),
    (["document", "knowledge", "rag", "engineering doc",
      "文档", "知识库", "规范", "标准", "知识"], "doc_engineer"),
    (["data", "excel", "report", "audit", "spreadsheet", "chart",
      "数据", "报表", "审计", "图表", "统计"], "data_analyst"),
    (["plan", "schedule", "track", "manage", "workflow",
      "规划", "计划", "排期", "跟踪", "进度", "项目管理"], "planner"),
]


def route_query(query: str) -> str:
    """根据 query 返回最匹配的 agent_id"""
    q = query.lower()
    scores = {}

    for keywords, agent_id in ROUTING_RULES:
        score = 0
        for kw in keywords:
            kwl = kw.lower()
            if kwl in q:
                score += 1
            elif kwl.rstrip() in q:
                score += 1
        if score > 0:
            scores[agent_id] = score

    if not scores:
        return "content_writer"

    max_score = max(scores.values())
    best = [aid for aid, s in scores.items() if s == max_score]
    return best[0]


def get_agent(agent_id: str) -> Optional[Agent]:
    return AGENTS.get(agent_id)


def get_agent_by_query(query: str) -> Agent:
    agent_id = route_query(query)
    return AGENTS.get(agent_id, AGENTS["content_writer"])


def list_agents() -> dict:
    return {k: {"name": v.name, "description": v.description, "icon": v.icon}
            for k, v in AGENTS.items()}


def generate_mcp_config(agent_id: str) -> dict:
    """为指定 agent 生成 opencode/Claude 可用的 MCP 配置片段"""
    agent = AGENTS.get(agent_id)
    if not agent:
        return {}

    config = {}
    for tool in agent.tools:
        server = tool.server
        if server not in config:
            config[server] = {"tools": [], "description": tool.description}
        config[server]["tools"].append(tool.name)

    return {
        "agent": agent.name,
        "mcp_servers": config,
    }


if __name__ == "__main__":
    print("=" * 50)
    print("MCP Router — 智能体路由表")
    print("=" * 50)

    for aid, agent in AGENTS.items():
        print(f"\n{agent.icon} {agent.name} ({aid})")
        print(f"   {agent.description}")
        print(f"   工具: {[t.name for t in agent.tools]}")

    print("\n" + "=" * 50)
    print("测试路由:")
    test_queries = [
        "帮我审查一下这个 PR",
        "写一篇关于 AI Agent 的文章",
        "调研一下竞品的最新动态",
        "生成一份数据报表",
        "整理项目文档",
        "规划下周的工作排期",
        "今天天气怎么样",  # fallback
    ]
    for q in test_queries:
        aid = route_query(q)
        agent = AGENTS[aid]
        print(f"  [{agent.icon}] {q[:30]}... → {agent.name}")
