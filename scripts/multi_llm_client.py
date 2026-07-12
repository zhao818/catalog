import os
import openai
from typing import Optional, List, Dict, Any
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass
class Backend:
    name: str
    base_url: str
    api_key: str
    models: List[str]
    priority: int


BACKENDS = [
    Backend(
        name="nvidia-free",
        base_url="https://integrate.api.nvidia.com/v1",
        api_key=os.getenv("NVIDIA_API_KEY", ""),
        models=[
            "deepseek-ai/deepseek-v4-pro",
            "nvidia/nemotron-3-ultra-550b-a55b",
            "meta/llama-3.1-70b-instruct",
            "meta/llama-3.1-405b-instruct",
            "google/gemma-2-27b-it",
            "mistralai/mistral-large-2411",
        ],
        priority=1,
    ),
    Backend(
        name="siliconflow",
        base_url="https://api.siliconflow.cn/v1",
        api_key=os.getenv("SILICONFLOW_API_KEY", ""),
        models=[
            "deepseek-ai/deepseek-v4-pro",
            "deepseek-ai/deepseek-v4-flash",
            "nvidia/nemotron-3-ultra",
            "meta/llama-3.1-70b-instruct",
            "meta/llama-3.1-405b-instruct",
            "google/gemma-2-27b-it",
            "mistralai/mistral-large-2411",
        ],
        priority=2,
    ),
    Backend(
        name="deepseek",
        base_url="https://api.deepseek.com",
        api_key=os.getenv("DEEPSEEK_API_KEY", ""),
        models=["deepseek-chat", "deepseek-reasoner"],
        priority=3,
    ),
    Backend(
        name="ollama",
        base_url="http://localhost:11434/v1",
        api_key="ollama",
        models=[
            "nemotron3-ultra:55b-q4",
            "llama3.1:70b-q4",
            "qwen2.5:72b",
            "deepseek-r1:70b",
        ],
        priority=4,
    ),
]


class MultiLLMClient:
    def __init__(self, preferred_model: Optional[str] = None):
        self.preferred_model = preferred_model
        self._clients: Dict[str, openai.OpenAI] = {}
        self._init_clients()

    def _init_clients(self):
        for b in sorted(BACKENDS, key=lambda x: x.priority):
            if b.api_key:
                self._clients[b.name] = openai.OpenAI(
                    base_url=b.base_url,
                    api_key=b.api_key,
                    timeout=60.0,
                )

    def _resolve_model(self, model: str) -> List[tuple[str, str]]:
        """返回 [(backend_name, actual_model_id), ...] 按优先级排序"""
        results = []
        for b in sorted(BACKENDS, key=lambda x: x.priority):
            if b.name not in self._clients:
                continue
            if model in b.models:
                results.append((b.name, model))
            elif model.split("/")[-1] in [m.split("/")[-1] for m in b.models]:
                for m in b.models:
                    if m.split("/")[-1] == model.split("/")[-1]:
                        results.append((b.name, m))
                        break
        if not results and self._clients:
            first_backend = next(iter(self._clients))
            results.append((first_backend, model))
        return results

    def chat(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        stream: bool = False,
        **kwargs,
    ) -> Any:
        model = model or self.preferred_model or "deepseek-ai/deepseek-v4-pro"
        candidates = self._resolve_model(model)

        last_err = None
        for backend_name, actual_model in candidates:
            client = self._clients[backend_name]
            try:
                resp = client.chat.completions.create(
                    model=actual_model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    stream=stream,
                    **kwargs,
                )
                if stream:
                    return self._stream_with_backend(resp, backend_name, actual_model)
                return resp
            except Exception as e:
                last_err = e
                print(f"[MultiLLM] {backend_name} ({actual_model}) 失败: {e}")
                continue

        raise RuntimeError(f"所有后端均失败，最后错误: {last_err}")

    def _stream_with_backend(self, stream, backend_name: str, model: str):
        for chunk in stream:
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta

    def list_models(self) -> Dict[str, List[str]]:
        return {b.name: b.models for b in BACKENDS if b.name in self._clients}

    def chat_simple(self, user_msg: str, system_msg: str = "You are a helpful assistant.", **kwargs) -> str:
        resp = self.chat(
            messages=[
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            **kwargs,
        )
        return resp.choices[0].message.content


def get_client(preferred_model: Optional[str] = None) -> MultiLLMClient:
    return MultiLLMClient(preferred_model)


if __name__ == "__main__":
    client = get_client()

    print("=== 可用后端 ===")
    for name, models in client.list_models().items():
        print(f"  {name}: {models[:3]}...")

    print("\n=== 测试对话 ===")
    try:
        print(client.chat_simple("用 Python 写个快速排序"))
    except Exception as e:
        print(f"失败: {e}")

    print("\n=== 测试流式 ===")
    try:
        for chunk in client.chat(
            messages=[{"role": "user", "content": "写一首关于 AI 的短诗"}],
            stream=True,
        ):
            print(chunk, end="", flush=True)
        print()
    except Exception as e:
        print(f"失败: {e}")