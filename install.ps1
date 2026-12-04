$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$env:PYTHONUTF8 = '1'

if ((Test-Path -LiteralPath 'runtime\READY') -and (Test-Path -LiteralPath 'runtime\python\python.exe')) {
    Write-Host 'Студия уже готова к работе. Закройте это окно и откройте Start.cmd в той же папке.'
    exit 0
}
function Check([string]$what) {
    if ($LASTEXITCODE -ne 0) { throw "$what (код $LASTEXITCODE)" }
}
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path','User') + ';' +
                [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + $env:Path
}
function Package([string]$id) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw "Для установки $id нужен winget. Установите «Установщик приложений» Microsoft или компонент вручную по README.md."
    }
    & winget install --id $id --exact --source winget --accept-source-agreements --accept-package-agreements
    # winget также может сообщить, что пакет уже установлен.
    if ($LASTEXITCODE -notin @(0,-1978335189)) { Write-Warning "winget вернул $LASTEXITCODE для $id. Проверяем наличие программы." }
    Refresh-Path
}
function Need([string]$exe,[string]$id) {
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { Package $id }
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { throw "$exe не найден. Перезапустите установку или добавьте программу в PATH." }
}
function Python311 {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        try { $found = & py -3.11 -c "import sys; print(sys.executable)" 2>$null } catch { $found = $null }
        if ($found -and $LASTEXITCODE -eq 0) { return $found }
    }
    foreach ($guess in @("$env:LOCALAPPDATA\Programs\Python\Python311\python.exe","$env:ProgramFiles\Python311\python.exe")) {
        if (Test-Path -LiteralPath $guess) { return $guess }
    }
}
try {
    $python = Python311
    if (-not $python) { Package 'Python.Python.3.11'; $python = Python311 }
    if (-not $python) { throw "Установите 64-битный Python 3.11 с python.org и повторите установку." }
    Need 'ffmpeg' 'Gyan.FFmpeg'
    Need 'ffprobe' 'Gyan.FFmpeg'
    Need 'ollama' 'Ollama.Ollama'
    if (-not (Test-Path '.venv\Scripts\python.exe')) {
        & $python -m venv .venv
        Check 'Создание окружения Python'
    }
    $appPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    & $appPython -m pip install --upgrade pip
    Check 'Обновление pip'
    & $appPython -m pip install -r requirements.txt
    Check 'Установка библиотек'
    & $appPython -c "import webview, cv2, faster_whisper"
    Check 'Проверка библиотек'
    $env:OLLAMA_HOST = '127.0.0.1:11434'
    try { $null = Invoke-RestMethod 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2 }
    catch {
        Start-Process -FilePath (Get-Command ollama).Source -ArgumentList 'serve' -WindowStyle Hidden
        $ready = $false
        for ($attempt=0; $attempt -lt 20; $attempt++) {
            Start-Sleep -Seconds 1
            try { $null = Invoke-RestMethod 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2; $ready=$true; break } catch {}
        }
        if (-not $ready) { throw "Запустите Ollama из меню Пуск и повторите установку." }
    }
    & ollama pull qwen2.5:7b
    Check 'Загрузка Qwen'
    & $appPython prepare_model.py
    Check 'Загрузка Whisper small'
    Write-Host 'Готово. Запустите Start.cmd.'
} catch {
    Write-Host $_ -ForegroundColor Red
    exit 1
}

