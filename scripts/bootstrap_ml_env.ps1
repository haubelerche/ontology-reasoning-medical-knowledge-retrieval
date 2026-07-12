$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    throw "Python 3.12 is missing. Install Python.Python.3.12 before bootstrapping."
}

$venv = Join-Path $root ".venv312"
if (-not (Test-Path -LiteralPath (Join-Path $venv "Scripts\python.exe"))) {
    & $python -m venv $venv
}
$venvPython = Join-Path $venv "Scripts\python.exe"
& $venvPython -m pip install -r (Join-Path $root "requirements-ml.txt")
& $venvPython -c "import torch; assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0))"
