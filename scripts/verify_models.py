from multi_llm_client import get_client

client = get_client()
models = client.list_models()
print('=== NVIDIA Free Models ===')
for m in models.get('nvidia-free', []):
    print(f'  {m}')
print(f'\nTotal: {len(models.get("nvidia-free", []))} models')
print(f'\nPriority order: siliconflow=1, nvidia-free=1, deepseek=3, ollama=4')

# Quick smoke test
print('\n=== Smoke Test ===')
try:
    result = client.chat_simple("hi", max_tokens=10)
    print(f"OK: {result[:50]}")
except Exception as e:
    print(f"FAIL: {e}")