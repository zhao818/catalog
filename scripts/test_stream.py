import requests, json

resp = requests.post(
    "http://localhost:4000/v1/messages",
    headers={"Content-Type": "application/json", "x-api-key": "sk-ant-dummy"},
    json={"model": "claude-sonnet-4-6-20250514", "max_tokens": 30, "messages": [{"role": "user", "content": "say hi in 3 words"}], "stream": True},
    stream=True,
    timeout=60,
)
for line in resp.iter_lines(decode_unicode=True):
    if line:
        print(line)
