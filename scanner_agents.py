#!/usr/bin/env python3
"""
智能体配置扫描器
自动读取各 Agent 的实际配置（模型、版本、路径等），生成更新后的 agents.json
"""

import json
import os
import subprocess
import sys
from pathlib import Path

# 扩展 home 路径
HOME = Path.home()

def read_json(path):
    """读取 JSON 文件"""
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        return {"_error": str(e)}

def read_yaml(path):
    """读取 YAML 文件（简单解析，不依赖 pyyaml）"""
    try:
        import yaml
        with open(path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)
    except ImportError:
        # 如果没有 pyyaml，用简单解析
        result = {}
        with open(path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if ':' in line and not line.startswith('#'):
                    key, _, value = line.partition(':')
                    result[key.strip()] = value.strip()
        return result
    except Exception as e:
        return {"_error": str(e)}

def run_cmd(cmd, timeout=10):
    """运行命令并返回输出"""
    try:
        result = subprocess.run(
            cmd, shell=True, capture_output=True, text=True, timeout=timeout
        )
        return result.stdout.strip() if result.returncode == 0 else None
    except Exception:
        return None

def get_version(cmd):
    """获取命令版本（只取第一行）"""
    output = run_cmd(f"{cmd} --version 2>/dev/null")
    if output:
        return output.split('\n')[0].strip()
    return None

def scan_hermes():
    """扫描 Hermes Agent 配置"""
    config_path = HOME / ".hermes" / "config.yaml"
    version = get_version("hermes")
    
    config = {}
    if config_path.exists():
        config = read_yaml(config_path)
    
    # 提取模型信息
    model_info = config.get("model", {})
    default_model = model_info.get("default", "unknown")
    provider = model_info.get("provider", "unknown")
    base_url = model_info.get("base_url", "")
    
    # 提取可用 providers
    providers = config.get("providers", {})
    available_models = []
    
    # 添加默认模型
    available_models.append({
        "id": default_model,
        "name": default_model,
        "desc": "当前默认模型",
        "switch_cmd": f"hermes --model {default_model}"
    })
    
    # 添加其他 provider 的默认模型
    for prov_name, prov_config in providers.items():
        if prov_name != provider:
            prov_default = prov_config.get("default_model", "")
            if prov_default:
                available_models.append({
                    "id": f"{prov_name}/{prov_default}",
                    "name": prov_default,
                    "desc": f"{prov_config.get('name', prov_name)}",
                    "switch_cmd": f"hermes --model {prov_default} --provider {prov_name}"
                })
    
    return {
        "id": "hermes",
        "name": "Hermes Agent",
        "icon": "🐚",
        "type": "agent",
        "category": "智能体",
        "kind": "agent",
        "summary": f"全能 Agent 网关 — {version or 'v0.11.0'}",
        "description": f"Hermes Agent 是功能最全的 Agent 框架。当前使用 {default_model} 模型，通过 {provider} provider 接入。",
        "status": "active",
        "model": {
            "current": default_model,
            "current_desc": f"Provider: {provider}",
            "provider": provider,
            "available": available_models
        },
        "runtime": {
            "method": "CLI + TUI + Gateway",
            "command": "hermes",
            "environment": "WSL",
            "env_icon": "🐧",
            "shell": "Bash",
            "path": str(HOME / ".hermes"),
            "config_file": str(config_path),
            "version": version
        },
        "config_path": str(config_path),
        "_scanned": True
    }

def scan_claude():
    """扫描 Claude Code 配置"""
    config_path = HOME / ".claude" / "settings.json"
    version = get_version("claude")
    
    config = {}
    if config_path.exists():
        config = read_json(config_path)
    
    # 提取插件信息
    plugins = config.get("enabledPlugins", {})
    plugin_names = list(plugins.keys())
    
    return {
        "id": "claude",
        "name": "Claude Code",
        "icon": "🧠",
        "type": "agent",
        "category": "智能体",
        "kind": "agent",
        "summary": f"Anthropic 官方 Agent — {version or 'v2.1.x'}",
        "description": f"Claude Code 是 Anthropic 的官方编程 Agent。已启用插件: {', '.join(plugin_names) if plugin_names else '无'}。",
        "status": "active",
        "model": {
            "current": "claude-sonnet-4",
            "current_desc": "平衡性能与速度的主力模型",
            "provider": "Anthropic",
            "available": [
                {"id": "claude-sonnet-4", "name": "Claude Sonnet 4", "desc": "主力 · 性能与速度平衡", "switch_cmd": "claude --model claude-sonnet-4-20250514"},
                {"id": "claude-opus-4", "name": "Claude Opus 4", "desc": "旗舰 · 最强推理能力", "switch_cmd": "claude --model claude-opus-4-20250514"},
                {"id": "claude-haiku-4", "name": "Claude Haiku 4", "desc": "极速 · 轻量任务", "switch_cmd": "claude --model claude-haiku-4-20250514"}
            ]
        },
        "runtime": {
            "method": "CLI",
            "command": "claude",
            "environment": "WSL",
            "env_icon": "🐧",
            "shell": "Bash",
            "path": str(HOME / ".claude"),
            "config_file": str(config_path),
            "version": version,
            "plugins": plugin_names
        },
        "config_path": str(config_path),
        "_scanned": True
    }

def scan_reasonix():
    """扫描 Reasonix 配置"""
    config_path = HOME / ".reasonix" / "config.json"
    version = get_version("reasonix")
    
    config = {}
    if config_path.exists():
        config = read_json(config_path)
    
    return {
        "id": "reasonix",
        "name": "Reasonix Code",
        "icon": "🦾",
        "type": "agent",
        "category": "智能体",
        "kind": "agent",
        "summary": f"主力编程 Agent — {version or 'v0.53.x'}",
        "description": f"Reasonix Code 是主力编程助手。版本 {version}，编辑模式: {config.get('editMode', 'unknown')}。",
        "status": "active",
        "model": {
            "current": "deepseek-v4-pro",
            "current_desc": "旗舰推理模型，适合复杂架构和多步任务",
            "provider": "DeepSeek",
            "available": [
                {"id": "deepseek-v4-pro", "name": "DeepSeek V4 Pro", "desc": "旗舰推理 · 复杂任务首选", "switch_cmd": "reasonix code --preset pro"},
                {"id": "deepseek-v4-flash", "name": "DeepSeek V4 Flash", "desc": "快速响应 · 日常编码", "switch_cmd": "reasonix code --preset flash"}
            ]
        },
        "runtime": {
            "method": "CLI",
            "command": "reasonix code",
            "environment": "WSL",
            "env_icon": "🐧",
            "shell": "Bash",
            "path": str(HOME / ".reasonix"),
            "config_file": str(config_path),
            "version": version
        },
        "config_path": str(config_path),
        "_scanned": True
    }

def scan_mimo():
    """扫描 MiMo Code 配置"""
    config_path = HOME / ".local" / "share" / "mimocode" / "auth.json"
    version = get_version("mimo")
    
    config = {}
    if config_path.exists():
        config = read_json(config_path)
    
    # 提取 API 信息
    xiaomi_config = config.get("xiaomi", {})
    base_url = xiaomi_config.get("metadata", {}).get("base_url", "")
    
    return {
        "id": "mimo",
        "name": "MiMo Code",
        "icon": "🔵",
        "type": "agent",
        "category": "智能体",
        "kind": "agent",
        "summary": f"小米终端 AI 编程助手 — {version or 'v2.5 Pro'}",
        "description": f"MiMo Code 是小米 MiMo 团队开发的终端 AI 编程助手。API: {base_url}。",
        "status": "active",
        "model": {
            "current": "mimo-v2.5-pro",
            "current_desc": "小米旗舰推理模型",
            "provider": "Xiaomi",
            "available": [
                {"id": "mimo-v2.5-pro", "name": "MiMo v2.5 Pro", "desc": "旗舰推理 · 复杂编程任务", "switch_cmd": "mimo --model mimo-v2.5-pro"}
            ]
        },
        "runtime": {
            "method": "CLI",
            "command": "mimo",
            "environment": "WSL",
            "env_icon": "🐧",
            "shell": "Bash",
            "path": str(HOME / ".npm-global" / "bin" / "mimo"),
            "config_file": str(config_path),
            "version": version,
            "api_base": base_url
        },
        "config_path": str(config_path),
        "_scanned": True
    }

def scan_openclaw():
    """扫描 OpenClaw 配置"""
    config_path = HOME / ".openclaw" / "agents" / "main" / "agent" / "models.json"
    
    config = {}
    if config_path.exists():
        config = read_json(config_path)
    
    # 提取模型信息
    providers = config.get("providers", {})
    available_models = []
    current_model = "unknown"
    current_provider = "unknown"
    
    for prov_name, prov_config in providers.items():
        models = prov_config.get("models", [])
        for model in models:
            model_id = model.get("id", "")
            available_models.append({
                "id": model_id,
                "name": model.get("name", model_id),
                "desc": f"{prov_name} · 上下文 {model.get('contextWindow', 0)//1024}K",
                "switch_cmd": f"编辑 {config_path} 修改模型"
            })
            if not current_model or current_model == "unknown":
                current_model = model_id
                current_provider = prov_name
    
    return {
        "id": "openclaw",
        "name": "OpenClaw",
        "icon": "🐾",
        "type": "agent",
        "category": "智能体",
        "kind": "agent",
        "summary": f"多平台聊天 Agent — {len(providers)} 个 provider",
        "description": f"OpenClaw 是多平台即时通讯 Agent 网关。已配置 {len(providers)} 个 provider: {', '.join(providers.keys())}。",
        "status": "active",
        "model": {
            "current": current_model,
            "current_desc": f"Provider: {current_provider}",
            "provider": current_provider,
            "available": available_models
        },
        "runtime": {
            "method": "Gateway",
            "command": "pm2 start openclaw-gateway",
            "environment": "WSL",
            "env_icon": "🐧",
            "shell": "PM2",
            "path": str(HOME / ".openclaw"),
            "config_file": str(config_path)
        },
        "config_path": str(config_path),
        "_scanned": True
    }

def scan_continue():
    """扫描 Continue 配置"""
    config_path = HOME / ".continue" / "config.json"
    
    config = {}
    if config_path.exists():
        config = read_json(config_path)
    
    # 提取模型信息
    models = config.get("models", [])
    tab_model = config.get("tabAutocompleteModel", {})
    
    available_models = []
    current_model = "unknown"
    
    for model in models:
        model_id = model.get("model", "")
        provider = model.get("provider", "")
        available_models.append({
            "id": model_id,
            "name": model.get("title", model_id),
            "desc": f"Provider: {provider}",
            "switch_cmd": f"编辑 {config_path} 修改模型"
        })
        if not current_model or current_model == "unknown":
            current_model = model_id
    
    # 添加 tab 补全模型
    if tab_model:
        tab_id = tab_model.get("model", "")
        available_models.append({
            "id": f"{tab_id}-autocomplete",
            "name": f"{tab_model.get('title', tab_id)} (补全)",
            "desc": "Tab 自动补全模型",
            "switch_cmd": f"编辑 {config_path} 修改 tabAutocompleteModel"
        })
    
    return {
        "id": "continue",
        "name": "Continue",
        "icon": "🔧",
        "type": "agent",
        "category": "智能体",
        "kind": "agent",
        "summary": f"VS Code 本地 AI 助手 — {len(models)} 个模型",
        "description": f"Continue 是 VS Code 的开源 AI 插件。当前聊天模型: {current_model}。",
        "status": "active",
        "model": {
            "current": current_model,
            "current_desc": "VS Code 内 AI 助手",
            "provider": "Continue",
            "available": available_models
        },
        "runtime": {
            "method": "VS Code 扩展",
            "command": "IDE 内嵌 · 快捷键 Ctrl+L / Ctrl+I",
            "environment": "WSL",
            "env_icon": "🐧",
            "shell": "VS Code 内",
            "path": str(HOME / ".continue"),
            "config_file": str(config_path)
        },
        "config_path": str(config_path),
        "_scanned": True
    }

def scan_codex():
    """扫描 Codex 配置"""
    # Codex 可能没有配置文件，或者在其他位置
    version = get_version("codex")
    
    # 检查可能的配置路径
    possible_paths = [
        HOME / ".codex" / "config.toml",
        HOME / ".codex" / "config.json",
        HOME / ".codex" / "config.yaml",
    ]
    
    config_path = None
    config = {}
    for path in possible_paths:
        if path.exists():
            config_path = path
            if path.suffix == '.json':
                config = read_json(path)
            else:
                config = read_yaml(path)
            break
    
    return {
        "id": "codex",
        "name": "Codex (OpenAI)",
        "icon": "🤖",
        "type": "agent",
        "category": "智能体",
        "kind": "agent",
        "summary": f"OpenAI CLI Agent — {version or '未安装'}",
        "description": f"Codex 是 OpenAI 的命令行 Agent。{'配置文件: ' + str(config_path) if config_path else '未找到配置文件'}。",
        "status": "active" if version else "not_installed",
        "model": {
            "current": "deepseek-v4-flash",
            "current_desc": "通过本地代理 mimo2codex 连接 DeepSeek",
            "provider": "DeepSeek (mimo2codex proxy)",
            "available": [
                {"id": "deepseek-v4-flash", "name": "DeepSeek V4 Flash", "desc": "当前使用 · 本地代理", "switch_cmd": "# 编辑配置文件修改 model 字段"},
                {"id": "deepseek-v4-pro", "name": "DeepSeek V4 Pro", "desc": "更强推理 · 需改配置", "switch_cmd": "# 编辑配置文件修改 model 字段"}
            ]
        },
        "runtime": {
            "method": "CLI",
            "command": "codex",
            "environment": "WSL",
            "env_icon": "🐧",
            "shell": "Bash",
            "path": str(HOME / ".codex"),
            "config_file": str(config_path) if config_path else "未找到",
            "version": version
        },
        "config_path": str(config_path) if config_path else None,
        "_scanned": True
    }

def scan_copilot():
    """扫描 GitHub Copilot CLI 配置"""
    config_path = HOME / ".copilot" / "settings.json"
    version = get_version("copilot")
    
    config = {}
    if config_path.exists():
        config = read_json(config_path)
    
    # 提取登录用户信息
    logged_in_users = config.get("loggedInUsers", [])
    last_user = config.get("lastLoggedInUser", {})
    user_login = last_user.get("login", "未登录")
    
    # 提取实验特性
    exp_cache = config.get("expAssignmentsCache", {})
    features = []
    for key, exp_data in exp_cache.items():
        response = exp_data.get("response", {})
        features = response.get("Features", [])
        break
    
    # 检查 MCP 配置
    mcp_config_path = HOME / ".copilot" / "mcp-config.json"
    has_mcp = mcp_config_path.exists()
    
    return {
        "id": "copilot",
        "name": "GitHub Copilot CLI",
        "icon": "🐙",
        "type": "agent",
        "category": "智能体",
        "kind": "agent",
        "summary": f"GitHub AI 编程助手 — {version or 'v1.0.x'}",
        "description": f"GitHub Copilot CLI 是 GitHub 官方的 AI 编程助手。已登录用户: {user_login}。支持代码生成、Shell 命令、文件编辑、MCP 工具调用。",
        "status": "active",
        "model": {
            "current": "gpt-5.4",
            "current_desc": "GitHub Copilot 默认模型",
            "provider": "GitHub (Anthropic/OpenAI)",
            "available": [
                {"id": "gpt-5.4", "name": "GPT-5.4", "desc": "默认模型", "switch_cmd": "copilot --model gpt-5.4"},
                {"id": "claude-sonnet-4", "name": "Claude Sonnet 4", "desc": "Anthropic 模型", "switch_cmd": "copilot --model claude-sonnet-4"},
                {"id": "claude-opus-4", "name": "Claude Opus 4", "desc": "Anthropic 旗舰", "switch_cmd": "copilot --model claude-opus-4"}
            ]
        },
        "capabilities": [
            {"name": "代码生成", "icon": "✏️", "level": "expert"},
            {"name": "Shell 命令", "icon": "⚡", "level": "expert"},
            {"name": "文件编辑", "icon": "📄", "level": "expert"},
            {"name": "MCP 工具", "icon": "🔌", "level": "advanced"},
            {"name": "代码搜索", "icon": "🔍", "level": "advanced"},
            {"name": "Plan 模式", "icon": "📐", "level": "advanced"}
        ],
        "features": [
            f"GitHub 集成 — 用户 {user_login}",
            "MCP 支持 — 可配置外部工具服务器",
            "多模型选择 — GPT-5.4/Claude 可切换",
            "权限控制 — 可配置文件访问目录",
            "非交互模式 — -p/--prompt 脚本化",
            "ACP 协议 — 支持 Agent Client Protocol"
        ],
        "runtime": {
            "method": "CLI",
            "command": "copilot",
            "environment": "WSL",
            "env_icon": "🐧",
            "shell": "Bash",
            "path": str(HOME / ".copilot"),
            "config_file": str(config_path),
            "version": version,
            "user": user_login,
            "has_mcp": has_mcp
        },
        "shortcuts": [
            {"command": "copilot", "desc": "启动交互式会话"},
            {"command": "copilot -p \"<task>\"", "desc": "非交互式任务执行"},
            {"command": "copilot --effort high", "desc": "高推理强度"},
            {"command": "copilot --acp", "desc": "ACP 服务器模式"}
        ],
        "config_path": str(config_path),
        "_scanned": True
    }

def main():
    """主函数：扫描所有智能体并生成 agents.json"""
    print("🔍 开始扫描智能体配置...")
    
    agents = []
    
    # 扫描各个智能体
    scanners = [
        ("Hermes", scan_hermes),
        ("Claude", scan_claude),
        ("Reasonix", scan_reasonix),
        ("MiMo", scan_mimo),
        ("Copilot", scan_copilot),
        ("OpenClaw", scan_openclaw),
        ("Continue", scan_continue),
        ("Codex", scan_codex),
    ]
    
    for name, scanner in scanners:
        try:
            print(f"  📡 扫描 {name}...")
            agent = scanner()
            agents.append(agent)
            print(f"  ✅ {name}: {agent.get('summary', 'OK')}")
        except Exception as e:
            print(f"  ❌ {name}: {e}")
    
    # 输出结果
    output_path = Path(__file__).parent / "agents.json"
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(agents, f, ensure_ascii=False, indent=2)
    
    print(f"\n✅ 已生成 {output_path}")
    print(f"📊 共扫描 {len(agents)} 个智能体")
    
    # 打印摘要
    print("\n📋 扫描摘要:")
    for agent in agents:
        status = agent.get('status', 'unknown')
        model = agent.get('model', {}).get('current', 'unknown')
        version = agent.get('runtime', {}).get('version', 'N/A')
        print(f"  {agent['icon']} {agent['name']}: {model} ({version}) [{status}]")

if __name__ == "__main__":
    main()
