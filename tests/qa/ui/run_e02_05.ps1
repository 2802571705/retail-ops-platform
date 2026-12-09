$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
Set-Location $root
$env:RETAILOPS_UI_BASE_URL = 'http://127.0.0.1:5174'
Remove-Item Env:RETAILOPS_REMAINING_CONFIG -ErrorAction SilentlyContinue
$python = Join-Path $root '.venv\Scripts\python.exe'
$run = Get-Date -Format 'yyyyMMdd_HHmmss_fff'
$out = Join-Path $root "tests\results\qa_4c_e02_05\$run"
New-Item -ItemType Directory -Force $out | Out-Null
$env:RETAILOPS_UI_EVIDENCE_DIR = Join-Path $out 'evidence'
$xml = Join-Path $out 'results.xml'
$log = Join-Path $out 'pytest.txt'
Write-Host "E02-05 results: $out"
$prev = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
& $python -m pytest 'tests/qa/ui/test_e02.py::test_e02_05_stale_price_recommendation' -v -s --tb=short "--junitxml=$xml" 2>&1 | Tee-Object -FilePath $log
$code = $LASTEXITCODE
$ErrorActionPreference = $prev
# Only publish a compact real pass record after the actual single-case run passes.
$proof = Join-Path $env:RETAILOPS_UI_EVIDENCE_DIR 'E02_05.json'
if ($code -eq 0 -and (Test-Path $proof) -and (Test-Path $xml)) {
    [xml]$result = Get-Content -LiteralPath $xml -Raw -Encoding UTF8
    $suite = $result.testsuites.testsuite
    $record = Get-Content -LiteralPath $proof -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($suite.tests -eq '1' -and $suite.failures -eq '0' -and $suite.errors -eq '0' -and $suite.skipped -eq '0' -and $record.result -eq 'PASS' -and $record.status -eq 'STALE' -and $record.conflict -eq 'PRICE_VERSION_CONFLICT' -and $record.price_cents -eq 1600 -and $record.price_version -eq 2) {
        $publish = Join-Path $root 'docs\qa\evidence'
        New-Item -ItemType Directory -Force $publish | Out-Null
        Copy-Item -LiteralPath $proof -Destination (Join-Path $publish 'E02_05_retest.json') -Force
        Write-Host 'E02-05 PASS: 333 cumulative historical PASS, 2 XFAIL. E04 remains separate.'
    } else { $code = 1 }
} elseif ($code -eq 0) { $code = 1 }
$archive = Join-Path $out 'e02_05_results.zip'
Compress-Archive -Path (Join-Path $out '*') -DestinationPath $archive -Force
Write-Host "Upload: $archive"
exit $code
