"""
Anthropic → OpenAI 翻译代理 — LiteLLM 替代
将 Claude Code 的 Anthropic Messages API 请求翻译为 OpenAI 格式
通过 multi_llm_client 自动降级（NVIDIA → SiliconFlow → DeepSeek）

端点:
  POST /v1/messages              → 对话生成（含 streaming）
  POST /v1/messages/count_tokens → Token 估算
  GET  /v1/models                 → 模型列表
  GET  /health                    → 健康检查

用法:
  python anthropic_proxy.py               # 默认端口 4000
  python anthropic_proxy.py --port 4001

Claude Code 配置（无需改）:
  ANTHROPIC_BASE_URL=http://localhost:4000
"""

import json
import time
import uuid
import argparse
import asyncio
from typing import List, Optional, Dict, Any, AsyncGenerator

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from multi_llm_client import get_client, MultiLLMClient

app = FastAPI(title="Anthropic Proxy (LiteLLM replacement)")
_client: MultiLLMClient = None

def get_multi_client():
    global _client
    if _client is None:
        _client = get_client()
    return _client

# ── Anthropic → OpenAI 转换 ──

def convert_request(body: dict) -> tuple:
    """将 Anthropic /v1/messages 请求体转为 OpenAI chat.completions 参数"""
    messages = []

    system = body.get("system")
    if system:
        if isinstance(system, list):
            texts = [b.get("text", "") for b in system if b.get("type") == "text"]
            messages.append({"role": "system", "content": "\n".join(texts)})
        else:
            messages.append({"role": "system", "content": str(system)})

    for msg in body.get("messages", []):
        role = msg.get("role", "user")
        content = msg.get("content", "")

        if isinstance(content, str):
            messages.append({"role": role, "content": content})
        elif isinstance(content, list):
            parts = []
            tool_calls = None
            for block in content:
                t = block.get("type", "")
                if t == "text":
                    parts.append({"type": "text", "text": block.get("text", "")})
                elif t == "image":
                    source = block.get("source", {})
                    if source.get("type") == "base64":
                        media_type = source.get("media_type", "image/png")
                        data = source.get("data", "")
                        parts.append({
                            "type": "image_url",
                            "image_url": {"url": f"data:{media_type};base64,{data}"},
                        })
                    elif source.get("type") == "url":
                        parts.append({
                            "type": "image_url",
                            "image_url": {"url": source.get("url", "")},
                        })
                elif t == "tool_use" and role == "assistant":
                    if tool_calls is None:
                        tool_calls = []
                    tool_calls.append({
                        "id": block.get("id", ""),
                        "type": "function",
                        "function": {
                            "name": block.get("name", ""),
                            "arguments": json.dumps(block.get("input", {})),
                        },
                    })
                elif t == "tool_result":
                    tool_id = block.get("tool_use_id", "")
                    result_content = block.get("content", "")
                    if isinstance(result_content, list):
                        text_parts = [b.get("text", "") for b in result_content if b.get("type") == "text"]
                        result_content = "\n".join(text_parts)
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_id,
                        "content": str(result_content),
                    })
                    return_to_user = False
                    if return_to_user:
                        messages.append({"role": "user", "content": str(result_content)})

            if parts and role != "tool":
                if len(parts) == 1 and parts[0]["type"] == "text":
                    messages.append({"role": role, "content": parts[0]["text"]})
                else:
                    texts = [p["text"] for p in parts if p["type"] == "text"]
                    combined = "\n".join(texts)
                    messages.append({"role": role, "content": combined or " "})

            if tool_calls:
                messages[-1]["tool_calls"] = tool_calls
        else:
            messages.append({"role": role, "content": str(content or "")})

    tools_raw = body.get("tools")
    tools = None
    if tools_raw:
        tools = []
        for t in tools_raw:
            func = {
                "type": "function",
                "function": {
                    "name": t.get("name", ""),
                    "description": t.get("description", ""),
                    "parameters": t.get("input_schema", {}),
                },
            }
            tools.append(func)

    tool_choice = body.get("tool_choice")
    if tool_choice == "any":
        tool_choice = "required"
    elif isinstance(tool_choice, dict) and tool_choice.get("type") == "tool":
        tool_choice = {"type": "function", "function": {"name": tool_choice.get("name", "")}}

    requested = body.get("model", "")
    has_tools = bool(body.get("tools"))
    if has_tools:
        model_map = {
            "claude-sonnet-4-6-20250514": "mimo-v2.5-pro",
            "claude-sonnet-4-6": "mimo-v2.5-pro",
            "claude-sonnet-4-20250514": "mimo-v2.5-pro",
            "claude-4-sonnet": "mimo-v2.5-pro",
            "claude-4": "mimo-v2.5-pro",
            "claude-3.5-sonnet": "mimo-v2.5-pro",
            "claude-3-haiku": "mimo-v2.5",
        }
        default = "mimo-v2.5-pro"
    else:
        model_map = {
            "claude-sonnet-4-6-20250514": "meta/llama-3.1-8b-instruct",
            "claude-sonnet-4-6": "meta/llama-3.1-8b-instruct",
            "claude-sonnet-4-20250514": "meta/llama-3.1-8b-instruct",
            "claude-4-sonnet": "meta/llama-3.1-8b-instruct",
            "claude-4": "meta/llama-3.1-8b-instruct",
            "claude-3.5-sonnet": "meta/llama-3.3-70b-instruct",
            "claude-3-haiku": "meta/llama-3.1-8b-instruct",
        }
        default = "meta/llama-3.1-8b-instruct"
    model = model_map.get(requested, default)

    kwargs = {
        "model": model,
        "messages": messages,
        "max_tokens": body.get("max_tokens", 4096),
        "temperature": body.get("temperature", 0.7),
        "top_p": body.get("top_p", 1.0),
        "stream": body.get("stream", False),
    }
    if body.get("stop_sequences"):
        kwargs["stop"] = body["stop_sequences"]
    if tools:
        kwargs["tools"] = tools
    if tool_choice:
        kwargs["tool_choice"] = tool_choice

    return kwargs


def convert_response(openai_resp: dict, model: str) -> dict:
    """将 OpenAI chat.completions 响应转为 Anthropic /v1/messages 格式"""
    choices = openai_resp.get("choices", [])
    if not choices:
        return {"id": f"msg_{uuid.uuid4().hex[:24]}", "type": "message", "role": "assistant", "content": [], "model": model, "stop_reason": "end_turn", "stop_sequence": None, "usage": {"input_tokens": 0, "output_tokens": 0}}
    choice = choices[0]
    message = choice.get("message", {})
    content_blocks = []

    text_content = message.get("content", "")
    tool_calls = message.get("tool_calls")

    if text_content:
        content_blocks.append({"type": "text", "text": text_content})

    if tool_calls:
        for tc in tool_calls:
            try:
                args = json.loads(tc["function"]["arguments"])
            except (json.JSONDecodeError, KeyError):
                args = {}
            content_blocks.append({
                "type": "tool_use",
                "id": tc.get("id", ""),
                "name": tc["function"]["name"],
                "input": args,
            })

    stop_reason_map = {
        "stop": "end_turn",
        "tool_calls": "tool_use",
        "length": "max_tokens",
    }
    usage_raw = openai_resp.get("usage", {})
    usage = {
        "input_tokens": usage_raw.get("prompt_tokens", 0),
        "output_tokens": usage_raw.get("completion_tokens", 0),
    }

    return {
        "id": f"msg_{uuid.uuid4().hex[:24]}",
        "type": "message",
        "role": "assistant",
        "content": content_blocks,
        "model": model,
        "stop_reason": stop_reason_map.get(choice.get("finish_reason", ""), "end_turn"),
        "stop_sequence": None,
        "usage": usage,
    }


async def convert_stream(backend_stream, model: str) -> AsyncGenerator[str, None]:
    """将 OpenAI 流式响应转为 Anthropic SSE 格式"""
    msg_id = f"msg_{uuid.uuid4().hex[:24]}"
    content_index = 0
    text_buffer = ""
    tool_calls_buffer = {}
    has_content = False
    chunk_count = 0

    yield f"event: message_start\ndata: {json.dumps({'type': 'message_start', 'message': {'id': msg_id, 'type': 'message', 'role': 'assistant', 'content': [], 'model': model, 'stop_reason': None, 'stop_sequence': None, 'usage': {'input_tokens': 0, 'output_tokens': 0}}})}\n\n"

    try:
        stream_iter = iter(backend_stream)
    except Exception as e:
        yield f"event: error\ndata: {json.dumps({'type': 'error', 'error': {'message': f'stream_iter: {e}'}})}\n\n"
        return

    for chunk in backend_stream:
        chunk_count += 1
        try:
            # 跳过 choices 为 None 或空列表的 chunk（例如仅含 usage 的尾包）
            if not chunk.choices:
                continue
            choices0 = chunk.choices[0]
            delta = choices0.delta if choices0.delta else {}
            finish = choices0.finish_reason
        except Exception as e:
            # 静默跳过异常的 chunk，不向客户端透传错误
            continue

        content = getattr(delta, "content", None)
        tc_delta = getattr(delta, "tool_calls", None)

        if content:
            if not has_content:
                has_content = True
                yield f"event: content_block_start\ndata: {json.dumps({'type': 'content_block_start', 'index': content_index, 'content_block': {'type': 'text', 'text': ''}})}\n\n"
                content_index += 1
            yield f"event: content_block_delta\ndata: {json.dumps({'type': 'content_block_delta', 'index': content_index - 1, 'delta': {'type': 'text_delta', 'text': content}})}\n\n"
            text_buffer += content

        if tc_delta:
            for tc in tc_delta:
                idx = tc.index
                if idx not in tool_calls_buffer:
                    tool_calls_buffer[idx] = {
                        "id": tc.id or "",
                        "name": "",
                        "arguments": "",
                        "started": False,
                    }
                if tc.id:
                    tool_calls_buffer[idx]["id"] = tc.id
                if tc.function:
                    if tc.function.name:
                        tool_calls_buffer[idx]["name"] = tc.function.name
                    if tc.function.arguments:
                        tool_calls_buffer[idx]["arguments"] += tc.function.arguments

                if not tool_calls_buffer[idx]["started"]:
                    tool_calls_buffer[idx]["started"] = True
                    yield f"event: content_block_start\ndata: {json.dumps({'type': 'content_block_start', 'index': content_index, 'content_block': {'type': 'tool_use', 'id': tool_calls_buffer[idx]['id'], 'name': tool_calls_buffer[idx]['name'], 'input': {}}})}\n\n"
                    content_index += 1

                yield f"event: content_block_delta\ndata: {json.dumps({'type': 'content_block_delta', 'index': content_index - 1, 'delta': {'type': 'input_json_delta', 'partial_json': tc.function.arguments if tc.function else ''}})}\n\n"

        if finish:
            for idx in sorted(tool_calls_buffer.keys()):
                yield f"event: content_block_stop\ndata: {json.dumps({'type': 'content_block_stop', 'index': content_index - len(tool_calls_buffer) + idx})}\n\n"

            if has_content:
                yield f"event: content_block_stop\ndata: {json.dumps({'type': 'content_block_stop', 'index': content_index - 1})}\n\n"

            stop_map = {"stop": "end_turn", "tool_calls": "tool_use", "length": "max_tokens"}
            usage = chunk.usage if chunk.usage else type('obj', (object,), {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0})
            yield f"event: message_delta\ndata: {json.dumps({'type': 'message_delta', 'delta': {'stop_reason': stop_map.get(finish, 'end_turn'), 'stop_sequence': None}, 'usage': {'output_tokens': getattr(usage, 'completion_tokens', 0)}})}\n\n"
            yield f"event: message_stop\ndata: {json.dumps({'type': 'message_stop'})}\n\n"

    if not text_buffer and not tool_calls_buffer:
        yield f"event: message_stop\ndata: {json.dumps({'type': 'message_stop'})}\n\n"


# ── HTTP 端点 ──

@app.get("/")
@app.head("/")
async def root():
    return {"ok": True, "proxy": "anthropic-proxy"}

@app.get("/health")
async def health():
    return {"status": "ok", "proxy": "anthropic-proxy"}


@app.get("/v1/models")
async def list_models():
    client = get_multi_client()
    backend_models = client.list_models()
    data = []
    for backend, models in backend_models.items():
        for m in models:
            data.append({"id": m, "object": "model", "created": 1, "owned_by": backend})
    return {"data": data, "object": "list"}


@app.post("/v1/messages")
async def messages(req: Request):
    body = await req.json()
    is_stream = body.get("stream", False)
    kwargs = convert_request(body)

    try:
        client = get_multi_client()
        openai_resp = client.chat(raw_stream=is_stream, **kwargs)

        if is_stream:
            # 使用完整的 convert_stream()，输出标准 Anthropic SSE 事件序列
            model = kwargs.get("model", "deepseek-ai/deepseek-v4-pro")
            return StreamingResponse(
                convert_stream(openai_resp, model),
                media_type="text/event-stream"
            )

        resp_dict = openai_resp if isinstance(openai_resp, dict) else openai_resp.model_dump()
        anthropic_resp = convert_response(resp_dict, kwargs["model"])
        return anthropic_resp

    except Exception as e:
        import traceback, sys
        traceback.print_exc(file=sys.stderr)
        return JSONResponse(status_code=500, content={
            "type": "error",
            "error": {"type": "internal_server_error", "message": str(e)},
        })


@app.post("/v1/messages/count_tokens")
async def count_tokens(req: Request):
    body = await req.json()
    text = ""
    for msg in body.get("messages", []):
        c = msg.get("content", "")
        if isinstance(c, str):
            text += c
        elif isinstance(c, list):
            for b in c:
                if b.get("type") == "text":
                    text += b.get("text", "")
    estimated = len(text) // 2
    return {"input_tokens": max(estimated, 1), "output_tokens": 0}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Anthropic→OpenAI 翻译代理")
    parser.add_argument("--port", type=int, default=4000, help="监听端口")
    parser.add_argument("--host", type=str, default="0.0.0.0", help="监听地址")
    args = parser.parse_args()

    print(f"\n  Anthropic Proxy (LiteLLM 替代) 已启动")
    print(f"  地址: http://{args.host}:{args.port}")
    print(f"  → Claude Code 指向: ANTHROPIC_BASE_URL=http://localhost:{args.port}")
    print(f"  → 后端: multi_llm_client 自动降级")
    print(f"  按 Ctrl+C 停止\n")
    uvicorn.run(app, host=args.host, port=args.port)
