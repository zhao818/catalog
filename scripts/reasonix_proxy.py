"""
Reasonix 统一代理 — 解决硬编码 DeepSeek API 端点问题
使 Reasonix 可通过 multi_llm_client 使用任意后端（NVIDIA/SiliconFlow/DeepSeek 自动降级）

端点:
  GET  /user/balance       → 返回 fake 余额（Reasonix 启动检查需要）
  GET  /models             → 返回可用模型列表
  POST /chat/completions   → 转发到 multi_llm_client 自动降级
  GET  /health             → 健康检查

用法:
  python reasonix_proxy.py             # 默认端口 3120
  python reasonix_proxy.py --port 3121

配置 ~/.reasonix/config.json:
  "baseUrl": "http://localhost:3120"
"""

import json
import argparse
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from multi_llm_client import get_client, MultiLLMClient

app = FastAPI(title="Reasonix Proxy")
_client: MultiLLMClient = None

def get_multi_client():
    global _client
    if _client is None:
        _client = get_client()
    return _client

AVAILABLE_MODELS = {
    "data": [
        {"id": "deepseek-ai/deepseek-v4-pro", "object": "model", "created": 1, "owned_by": "multi-llm"},
        {"id": "deepseek-ai/deepseek-v4-flash", "object": "model", "created": 1, "owned_by": "multi-llm"},
        {"id": "deepseek-chat", "object": "model", "created": 1, "owned_by": "multi-llm"},
        {"id": "deepseek-reasoner", "object": "model", "created": 1, "owned_by": "multi-llm"},
        {"id": "qwen/qwen3.5-397b-a17b", "object": "model", "created": 1, "owned_by": "multi-llm"},
        {"id": "nvidia/nemotron-3-ultra-550b-a55b", "object": "model", "created": 1, "owned_by": "multi-llm"},
    ],
    "object": "list",
}

FAKE_BALANCE = {
    "balance_infos": [
        {"total_balance": "999.00", "currency": "USD", "is_available": True}
    ],
    "is_available": True,
}


@app.get("/health")
async def health():
    return {"status": "ok", "proxy": "reasonix-proxy"}


@app.get("/user/balance")
async def get_balance():
    """Reasonix 启动时调用来验证 API 连通性"""
    return FAKE_BALANCE


@app.get("/models")
async def list_models():
    return AVAILABLE_MODELS


@app.post("/chat/completions")
async def chat_completions(req: Request):
    body = await req.json()
    messages = body.get("messages", [])
    model = body.get("model", "deepseek-ai/deepseek-v4-pro")
    # NVIDIA models (no tool support, for text-only requests)
    # Mimo models (supports tools, used when tools present)
    MODEL_MAP = {
        "deepseek-v4-pro": "mimo-v2.5-pro",
        "deepseek-ai/deepseek-v4-pro": "mimo-v2.5-pro",
        "deepseek-v4-flash": "mimo-v2.5",
        "deepseek-ai/deepseek-v4-flash": "mimo-v2.5",
        "nemotron-3-ultra-550b": "nvidia/nemotron-3-ultra-550b-a55b",
    }
    model = MODEL_MAP.get(model, model)
    temperature = body.get("temperature", 0.7)
    max_tokens = body.get("max_tokens", 32768)
    stream = body.get("stream", False)

    try:
        client = get_multi_client()
        kwargs = {}
        for key in ("tools", "tool_choice", "stop", "frequency_penalty", "presence_penalty", "top_p"):
            if body.get(key) is not None:
                kwargs[key] = body[key]
        resp = client.chat(
            messages=messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=stream,
            raw_stream=True,
            **kwargs,
        )

        if stream:
            from fastapi.responses import StreamingResponse
            
            async def event_stream():
                for chunk in resp:
                    choice = chunk.choices[0] if chunk.choices else None
                    if not choice:
                        continue
                    delta = choice.delta
                    out_delta = {}
                    if delta and delta.content:
                        out_delta["content"] = delta.content
                    if delta and delta.tool_calls:
                        tc_list = []
                        for tc in delta.tool_calls:
                            t = {"index": tc.index, "id": tc.id, "type": "function", "function": {}}
                            if tc.function:
                                if tc.function.name:
                                    t["function"]["name"] = tc.function.name
                                if tc.function.arguments:
                                    t["function"]["arguments"] = tc.function.arguments
                            tc_list.append(t)
                        out_delta["tool_calls"] = tc_list
                    if out_delta:
                        yield f"data: {json.dumps({'id': 'chatcmpl-proxy', 'object': 'chat.completion.chunk', 'choices': [{'index': 0, 'delta': out_delta, 'finish_reason': None}]})}\n\n"
                    if choice.finish_reason:
                        yield f"data: {json.dumps({'id': 'chatcmpl-proxy', 'object': 'chat.completion.chunk', 'choices': [{'index': 0, 'delta': {}, 'finish_reason': choice.finish_reason}]})}\n\n"
                        break
                yield "data: [DONE]\n\n"
            
            return StreamingResponse(event_stream(), media_type="text/event-stream")

        if not resp.choices:
            return {"id": "chatcmpl-proxy", "object": "chat.completion", "choices": [], "usage": {}}
        choice = resp.choices[0]
        msg = {"role": "assistant", "content": choice.message.content or ""}
        if choice.message.tool_calls:
            msg["tool_calls"] = [
                {"id": tc.id, "type": "function", "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                for tc in choice.message.tool_calls
            ]
        return {
            "id": "chatcmpl-proxy",
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "message": msg,
                    "finish_reason": choice.finish_reason or "stop",
                }
            ],
            "usage": {
                "prompt_tokens": resp.usage.prompt_tokens if resp.usage else 0,
                "completion_tokens": resp.usage.completion_tokens if resp.usage else 0,
                "total_tokens": resp.usage.total_tokens if resp.usage else 0,
            },
        }
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e), "type": type(e).__name__})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Reasonix 统一代理")
    parser.add_argument("--port", type=int, default=3120, help="监听端口")
    args = parser.parse_args()
    print(f"\n  Reasonix Proxy 已启动")
    print(f"  地址: http://0.0.0.0:{args.port}")
    print(f"  → Reasonix 配置: ~/.reasonix/config.json 中 baseUrl")
    print(f"  按 Ctrl+C 停止\n")
    uvicorn.run(app, host="0.0.0.0", port=args.port)
