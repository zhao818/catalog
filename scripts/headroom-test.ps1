# headroom-test.ps1 — 快速测试 Headroom 压缩效果
# 用法: .\headroom-test.ps1 ["可选: 自定义JSON或文本"]

param([string]$text = "")

if ($text) {
    python "$env:USERPROFILE\catalog\scripts\multi_llm_client.py" --compress "$text"
} else {
    # 测试: 100条日志中埋一条FATAL
    python -c "
import json, sys
sys.path.insert(0, r'$env:USERPROFILE\catalog\scripts')
from multi_llm_client import SmartCrusher

logs = [{'level':'INFO','service':f'svc-{i%5}','message':f'request ok - latency={50+i}ms'} for i in range(100)]
logs[67] = {'level':'FATAL','service':'payment-gateway','message':'Connection pool exhausted','error_code':'PG-5523'}
raw = json.dumps(logs, indent=2)

crusher = SmartCrusher()
compressed, saved = crusher.compress(raw)
tokens_saved = saved // 4
pct = round((1 - len(compressed)/len(raw)) * 100, 1) if len(raw) > 0 else 0
print(f'原始: {len(raw):,} chars (~{len(raw)//4:,} tokens)')
print(f'压缩后: {len(compressed):,} chars (~{len(compressed)//4:,} tokens)')
print(f'节省: {saved:,} chars (~{tokens_saved:,} tokens, {pct}%)')
print()
print('=== 压缩后内容 ===')
print(compressed[:600])
"
}
