param(
    [int]$Port = 8080,
    [int]$ContextSize = 4096,
    [int]$Slots = 2,
    [string]$RuntimeDir = "models/llama.cpp",
    [string]$Model = "models/qwen2.5-7b-instruct-gguf/qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$server = Get-ChildItem -LiteralPath (Join-Path $RepoRoot $RuntimeDir) -Recurse -Filter "llama-server.exe" |
    Select-Object -First 1
if (-not $server) {
    throw "llama-server.exe not found. Run scripts/setup_llama_cpp.ps1 first."
}
$modelPath = Join-Path $RepoRoot $Model
if (-not (Test-Path -LiteralPath $modelPath)) {
    throw "Model shard not found: $modelPath"
}

& $server.FullName `
    --model $modelPath `
    --host 127.0.0.1 `
    --port $Port `
    --ctx-size $ContextSize `
    --n-gpu-layers 99 `
    --parallel $Slots `
    --jinja
exit $LASTEXITCODE
