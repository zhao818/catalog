# mcp-route.ps1 — 查 query 该路由到哪个智能体
# 用法: .\mcp-route.ps1 "帮我审查这个 PR"
#       .\mcp-route.ps1 --list

param(
    [string]$query = ""
)

if ($query -eq "--list" -or $query -eq "-l") {
    python "$env:USERPROFILE\catalog\scripts\mcp_router.py"
    exit
}

if (-not $query) {
    Write-Host "用法:" -ForegroundColor Yellow
    Write-Host "  .\mcp-route.ps1 ""你的问题""" -ForegroundColor Cyan
    Write-Host "  .\mcp-route.ps1 --list" -ForegroundColor Cyan
    exit
}

python -c "
import sys
sys.path.insert(0, r'$env:USERPROFILE\catalog\scripts')
from mcp_router import route_query, get_agent

agent = get_agent(route_query('$($query -replace "'","''")'))
print(f'路由结果 → {agent.icon} {agent.name}')
print(f'描述: {agent.description}')
print(f'建议工具: {[t.name for t in agent.tools]}')
print(f'System prompt 片段: {agent.system_prompt[:100]}...')
"
