param(
    [string]$RuntimeDir = "models/llama.cpp",
    [string]$ModelDir = "models/qwen2.5-7b-instruct-gguf",
    [string]$CudaVersion = "12.4"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$RuntimePath = Join-Path $RepoRoot $RuntimeDir
$ModelPath = Join-Path $RepoRoot $ModelDir
$DownloadPath = Join-Path $RepoRoot "models/.downloads"
New-Item -ItemType Directory -Force -Path $RuntimePath, $ModelPath, $DownloadPath | Out-Null

$release = Invoke-RestMethod -Uri "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest"
$runtimeAsset = $release.assets | Where-Object {
    $_.name -eq "llama-$($release.tag_name)-bin-win-cuda-$CudaVersion-x64.zip"
} | Select-Object -First 1
$cudaAsset = $release.assets | Where-Object {
    $_.name -eq "cudart-llama-bin-win-cuda-$CudaVersion-x64.zip"
} | Select-Object -First 1
if (-not $runtimeAsset -or -not $cudaAsset) {
    throw "No official Windows CUDA $CudaVersion assets found in llama.cpp $($release.tag_name)"
}

foreach ($asset in @($runtimeAsset, $cudaAsset)) {
    $archive = Join-Path $DownloadPath $asset.name
    if (-not (Test-Path -LiteralPath $archive)) {
        Write-Host "Downloading $($asset.name)"
        Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $archive
    }
    Expand-Archive -LiteralPath $archive -DestinationPath $RuntimePath -Force
}

$modelFiles = @(
    "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf",
    "qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf"
)
$expectedSizes = @{
    "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf" = 3993201344
    "qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf" = 689872288
}
$needsModelDownload = $false
foreach ($file in $modelFiles) {
    $destination = Join-Path $ModelPath $file
    if (-not (Test-Path -LiteralPath $destination) -or
        (Get-Item -LiteralPath $destination).Length -ne $expectedSizes[$file]) {
        $needsModelDownload = $true
    }
}
if ($needsModelDownload) {
    Write-Host "Downloading Qwen2.5-7B Q4_K_M shards with Hugging Face Xet"
    & uvx --from "huggingface_hub[hf_xet]" hf download `
        Qwen/Qwen2.5-7B-Instruct-GGUF `
        --include "*q4_k_m*" `
        --local-dir $ModelPath
    if ($LASTEXITCODE -ne 0) {
        throw "Hugging Face model download failed with exit code $LASTEXITCODE"
    }
}
foreach ($file in $modelFiles) {
    $destination = Join-Path $ModelPath $file
    if ((Get-Item -LiteralPath $destination).Length -ne $expectedSizes[$file]) {
        throw "Model shard has unexpected size: $destination"
    }
}

$server = Get-ChildItem -LiteralPath $RuntimePath -Recurse -Filter "llama-server.exe" |
    Select-Object -First 1
if (-not $server) {
    throw "llama-server.exe was not found after extraction"
}
Write-Host "llama.cpp=$($release.tag_name)"
Write-Host "server=$($server.FullName)"
Write-Host "model=$(Join-Path $ModelPath $modelFiles[0])"
