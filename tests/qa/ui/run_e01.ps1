$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'

$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
Set-Location $root

$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw "Virtual env not found: $python" }

$run = Get-Date -Format 'yyyyMMdd_HHmmss'
$out = Join-Path $root "tests\results\qa_4c_e01\$run"
New-Item -ItemType Directory -Force $out | Out-Null

$env:RETAILOPS_UI_CONTEXT      = Join-Path $out 'ui_context.json'
$env:RETAILOPS_UI_EVIDENCE_DIR = Join-Path $out 'evidence'
$env:RETAILOPS_UI_BASE_URL = 'http://127.0.0.1:5174'

$resultsXml = Join-Path $out 'results.xml'
$pytestLog  = Join-Path $out 'pytest.txt'

Write-Host "QA.4C E01 output dir: $out"
& $python tests\qa\ui\prepare.py --output $env:RETAILOPS_UI_CONTEXT
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$prevEAP = $ErrorActionPreference
$ErrorActionPreference = 'Continue'

& $python -m pytest tests\qa\ui\test_e01.py -v -s --tb=short "--junitxml=$resultsXml" 2>&1 |
    Tee-Object -FilePath $pytestLog
$testExit = $LASTEXITCODE

$ErrorActionPreference = $prevEAP

Write-Host ""
Write-Host "QA.4C E01 pytest log : $pytestLog"
Write-Host "QA.4C E01 results xml: $resultsXml"
Write-Host "QA.4C E01 evidence   : $(Join-Path $out 'evidence')"
exit $testExit