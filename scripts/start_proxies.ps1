# 启动所有本地代理

Write-Host "=== 启动本地代理 ===" -ForegroundColor Cyan

# 1. NVIDIA Proxy (用于 WorkBuddy DeepSeek 模型，拦截 thinking 参数)
$nvidiaProc = Get-Process -Name "python" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match "nvidia_proxy" }
if (-not $nvidiaProc) {
    Start-Process -WindowStyle Hidden -FilePath "python" -ArgumentList "C:\Users\zhaot\catalog\scripts\nvidia_proxy.py"
    Write-Host "  ✅ NVIDIA Proxy 已启动 (port 18000)" -ForegroundColor Green
} else {
    Write-Host "  ✅ NVIDIA Proxy 已在运行" -ForegroundColor Green
}

# 2. Reasonix Proxy (多后端自动降级)
$reasonixProc = Get-Process -Name "python" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match "reasonix_proxy" }
if (-not $reasonixProc) {
    Start-Process -WindowStyle Hidden -FilePath "python" -ArgumentList "C:\Users\zhaot\catalog\scripts\reasonix_proxy.py --port 3120"
    Write-Host "  ✅ Reasonix Proxy 已启动 (port 3120)" -ForegroundColor Green
} else {
    Write-Host "  ✅ Reasonix Proxy 已在运行" -ForegroundColor Green
}

# 3. Anthropic Proxy (Claude Code 协议转换)
$anthropicProc = Get-Process -Name "python" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match "anthropic_proxy" }
if (-not $anthropicProc) {
    Start-Process -WindowStyle Hidden -FilePath "python" -ArgumentList "C:\Users\zhaot\catalog\scripts\anthropic_proxy.py"
    Write-Host "  ✅ Anthropic Proxy 已启动 (port 4000)" -ForegroundColor Green
} else {
    Write-Host "  ✅ Anthropic Proxy 已在运行" -ForegroundColor Green
}

Write-Host "=== 全部就绪 ===" -ForegroundColor Cyan
