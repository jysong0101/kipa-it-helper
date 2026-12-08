# 새 PC 설치와 동작 확인을 한 번에 한다. 여러 번 돌려도 된다(있는 것은 건너뛴다).
#
# 실행(저장소 폴더에서):
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
# 옵션:
#   -Mock            실제 모델 없이 mock 설정으로 확인 (config\settings.toml이 없을 때만 의미 있음)
#   -InstallOllama   Ollama가 없으면 winget으로 설치
#   -SkipEval        평가(evaluate.py) 생략
#
# 이 스크립트는 config\settings.toml이 이미 있으면 바꾸지 않는다.
# Windows PowerShell 5.1에서도 돌도록 쓴다(파일은 UTF-8 BOM으로 저장해야 한글이 깨지지 않는다).

param(
    [switch]$Mock,
    [switch]$InstallOllama,
    [switch]$SkipEval
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"

$Results = New-Object System.Collections.ArrayList
function Add-Result($step, $ok, $note) {
    [void]$Results.Add([pscustomobject]@{ 단계 = $step; 결과 = $(if ($ok) { "통과" } else { "실패" }); 메모 = $note })
    $color = $(if ($ok) { "Green" } else { "Red" })
    Write-Host ("[{0}] {1} {2}" -f $(if ($ok) { "통과" } else { "실패" }), $step, $note) -ForegroundColor $color
}
function Show-Summary {
    Write-Host ""
    Write-Host "===== 요약 =====" -ForegroundColor Cyan
    $Results | Format-Table -AutoSize | Out-String | Write-Host
}
function Stop-WithError($step, $note) {
    Add-Result $step $false $note
    Show-Summary
    exit 1
}
function Invoke-Py {
    # 가상환경 Python으로 실행하고 출력은 그대로 보여 준다. 종료 코드를 돌려준다.
    & $VenvPy @args | Out-Host
    return $LASTEXITCODE
}

Write-Host "저장소: $Root" -ForegroundColor Cyan

# 1. Python 3.11 이상
$PyCmd = $null
foreach ($c in @(@("py", "-3"), @("python"))) {
    if (Get-Command $c[0] -ErrorAction SilentlyContinue) {
        $exe = $c[0]; $pre = @($c | Select-Object -Skip 1)
        $ver = & $exe @pre -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $ver) { $PyCmd = $c; break }
    }
}
if (-not $PyCmd) { Stop-WithError "Python" "Python을 찾지 못했습니다. python.org에서 3.11 이상을 설치하세요(설치 시 'Add python.exe to PATH' 체크)." }
$parts = $ver.Split(".")
if ([int]$parts[0] -lt 3 -or ([int]$parts[0] -eq 3 -and [int]$parts[1] -lt 11)) {
    Stop-WithError "Python" "Python $ver 입니다. 3.11 이상이 필요합니다."
}
Add-Result "Python" $true "$ver ($($PyCmd -join ' '))"

# 2. 가상환경과 패키지
$VenvPy = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
    $exe = $PyCmd[0]; $pre = @($PyCmd | Select-Object -Skip 1)
    & $exe @pre -m venv .venv
    if ($LASTEXITCODE -ne 0) { Stop-WithError "가상환경" "python -m venv .venv 실패" }
}
& $VenvPy -m pip install --disable-pip-version-check -q -r requirements.txt | Out-Host
if ($LASTEXITCODE -ne 0) { Stop-WithError "패키지 설치" "pip install -r requirements.txt 실패(프록시·인터넷 확인)" }
Add-Result "패키지 설치" $true ".venv, requirements.txt"

# 3. 설정 파일
$Settings = Join-Path $Root "config\settings.toml"
if (Test-Path $Settings) {
    Add-Result "설정" $true "기존 config\settings.toml 사용(바꾸지 않음)"
} else {
    $src = $(if ($Mock) { "config\settings.example.toml" } else { "config\settings.ollama.example.toml" })
    Copy-Item $src $Settings
    Add-Result "설정" $true "$src 를 config\settings.toml로 복사"
}
$emb = & $VenvPy -c "from app.config import load_settings; e = load_settings()['embedding']; print(e['provider'], e.get('model', ''), e.get('base_url', ''))"
if ($LASTEXITCODE -ne 0) { Stop-WithError "설정 검사" "config\settings.toml을 읽지 못했습니다(위 오류 참고)." }
$embParts = "$emb".Trim().Split(" ")
$provider = $embParts[0]; $model = $embParts[1]; $baseUrl = $(if ($embParts.Count -gt 2) { $embParts[2] } else { "" })
Add-Result "설정 검사" $true "임베딩 $provider $model"

# 4. 테스트 (모델 불필요)
if ((Invoke-Py -m unittest discover -s tests) -ne 0) { Stop-WithError "테스트" "unittest 실패" }
Add-Result "테스트" $true "python -m unittest"

# 5. Ollama와 임베딩 모델 (Ollama 주소를 쓰는 설정일 때만)
if ($provider -eq "openai_compat" -and $baseUrl -match "11434") {
    if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
        if ($InstallOllama) {
            winget install -e --id Ollama.Ollama --accept-source-agreements --accept-package-agreements | Out-Host
            $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
        }
        if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
            Stop-WithError "Ollama" "ollama 명령이 없습니다. -InstallOllama 옵션으로 다시 실행하거나 winget install Ollama.Ollama 후 새 PowerShell에서 다시 실행하세요."
        }
    }
    $apiBase = $baseUrl -replace "/v1/?$", ""
    $up = $false
    for ($i = 0; $i -lt 30; $i++) {
        try { Invoke-RestMethod "$apiBase/api/tags" -TimeoutSec 3 | Out-Null; $up = $true; break } catch {
            if ($i -eq 0) { Start-Process ollama -ArgumentList "serve" -WindowStyle Hidden }
            Start-Sleep -Seconds 2
        }
    }
    if (-not $up) { Stop-WithError "Ollama" "$apiBase 에 연결하지 못했습니다. 작업 표시줄에서 Ollama를 실행하세요." }
    $tags = Invoke-RestMethod "$apiBase/api/tags"
    $have = @($tags.models | Where-Object { $_.name -eq $model -or $_.name -eq "$($model):latest" }).Count -gt 0
    if (-not $have) {
        Write-Host "$model 모델을 받습니다(bge-m3는 약 1.2GB)..." -ForegroundColor Yellow
        ollama pull $model | Out-Host
        if ($LASTEXITCODE -ne 0) { Stop-WithError "임베딩 모델" "ollama pull $model 실패" }
    }
    Add-Result "Ollama" $true "$apiBase, 모델 $model"
} else {
    Add-Result "Ollama" $true "건너뜀(임베딩이 $provider)"
}

# 6. 사례 엑셀 → JSONL
$excel = & $VenvPy -c "from app.config import load_settings; print(load_settings()['data']['excel'])"
if (-not (Test-Path (Join-Path $Root $excel))) {
    Stop-WithError "사례 엑셀" "$excel 이 없습니다. 사례 엑셀을 이 위치로 복사한 뒤 다시 실행하세요(저장소에는 올라가지 않음)."
}
if ((Invoke-Py scripts\convert.py) -ne 0) { Stop-WithError "엑셀 변환" "convert.py 오류(위 출력의 오류 행을 엑셀에서 고치세요)" }
Add-Result "엑셀 변환" $true "data\cases.jsonl"

# 7. 벡터화(인덱스)
if ((Invoke-Py scripts\build_index.py) -ne 0) { Stop-WithError "벡터화" "build_index.py 실패" }
Add-Result "벡터화" $true "data\index\"

# 8. 평가
if (-not $SkipEval) {
    if ((Invoke-Py scripts\evaluate.py) -ne 0) { Stop-WithError "평가" "evaluate.py 실패" }
    Add-Result "평가" $true "data\eval\*.csv (결과는 PROGRESS.md 표와 비교)"
}

# 9. 웹 서버를 잠깐 띄워 /api/health 확인
$port = 8765
$log = Join-Path $env:TEMP "kipa-setup-server.log"
$proc = Start-Process $VenvPy -ArgumentList "-m", "app.server", "--host", "127.0.0.1", "--port", "$port" `
    -WorkingDirectory $Root -WindowStyle Hidden -PassThru -RedirectStandardOutput $log -RedirectStandardError "$log.err"
$health = $null
for ($i = 0; $i -lt 90; $i++) {
    try { $health = Invoke-RestMethod "http://127.0.0.1:$port/api/health" -TimeoutSec 3; break } catch { Start-Sleep -Seconds 2 }
    if ($proc.HasExited) { break }
}
if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
if (-not $health) { Stop-WithError "웹 서버" "/api/health 응답 없음. 로그: $log.err" }
Add-Result "웹 서버" $true "사례 $($health.cases)건, 임베딩 $($health.embedding)"

Show-Summary
Write-Host "모두 통과했습니다. 서버 실행: .venv\Scripts\python.exe -m app.server  →  http://127.0.0.1:8000" -ForegroundColor Green
exit 0
