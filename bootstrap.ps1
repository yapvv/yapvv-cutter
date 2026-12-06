param([switch]$CheckOnly)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$env:PYTHONUTF8='1'
$env:PIP_DISABLE_PIP_VERSION_CHECK='1'
$ProgressPreference='SilentlyContinue'
$store=$env:CUTTER_INSTALL_HOME
$near=$env:CUTTER_EXE_DIR
function Stage($line){Write-Host ">> $line"}
function SignedSetup($url,$publisher,$options){
    $file=Join-Path $store 'vendor-setup.exe'
    Invoke-WebRequest $url -UseBasicParsing -OutFile $file
    $sig=Get-AuthenticodeSignature $file
    if($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notlike "*$publisher*"){throw "Не прошла проверка подписи: $publisher"}
    $p=Start-Process -FilePath $file -ArgumentList $options -WindowStyle Hidden -PassThru
    if(!$p.WaitForExit(600000)){throw "Installation did not exit within 10 minutes: $publisher"}
    if($p.ExitCode){throw "Установщик $publisher вернул код $($p.ExitCode)"}
}
function RuntimeReady {
    foreach($branch in 'HKLM:\SOFTWARE\WOW6432Node','HKLM:\SOFTWARE','HKCU:\SOFTWARE'){
        if(Get-ItemProperty "$branch\Microsoft\EdgeUpdate\Clients\*" -ErrorAction SilentlyContinue | Where-Object {$_.name -like '*WebView2*' -and $_.pv -and $_.pv -ne '0.0.0.0'}){return $true}
    }
    return $false
}
function PythonReady($path){
    if(!$path -or !(Test-Path -LiteralPath $path)){return $false}
    & $path -c "import sys,struct;sys.exit(not(sys.version_info[:2]==(3,11) and struct.calcsize('P')==8))"
    return $LASTEXITCODE -eq 0
}
try{
    Set-Location -LiteralPath $PSScriptRoot
    Stage 'Проверяем WebView2'
    if(!(RuntimeReady)){
        SignedSetup 'https://go.microsoft.com/fwlink/p/?LinkId=2124703' 'Microsoft Corporation' '/silent /install'
        if(!(RuntimeReady)){throw 'Не удалось установить WebView2'}
    }
    $env:Path="$near\runtime\ffmpeg\bin;$store\ffmpeg;$env:LOCALAPPDATA\Microsoft\WinGet\Links;$env:LOCALAPPDATA\Programs\Ollama;$env:Path"
    Stage 'Проверяем FFmpeg и FFprobe'
    if(!(Get-Command ffmpeg.exe -ErrorAction SilentlyContinue) -or !(Get-Command ffprobe.exe -ErrorAction SilentlyContinue)){
        Stage 'Загружаем комплект FFmpeg'
        $zip=Join-Path $store 'ffmpeg.zip'
        Invoke-WebRequest 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -UseBasicParsing -OutFile $zip
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $archive=[IO.Compression.ZipFile]::OpenRead($zip)
        try{
            $bin=New-Item "$store/ffmpeg" -ItemType Directory -Force
            foreach($name in 'ffmpeg.exe','ffprobe.exe'){
                $entry=$archive.Entries | Where-Object Name -eq $name | Select-Object -First 1
                [IO.Compression.ZipFileExtensions]::ExtractToFile($entry,(Join-Path $bin.FullName $name),$true)
            }
        }finally{$archive.Dispose()}
        Remove-Item -LiteralPath $zip
    }
    foreach($tool in 'ffmpeg.exe','ffprobe.exe'){ & $tool -version | Out-Null; if($LASTEXITCODE){throw "$tool не запускается"} }
    Stage 'Проверяем Python и библиотеки'
    $python=$null
    foreach($candidate in "$near/.venv/Scripts/python.exe","$store/venv/Scripts/python.exe","$near/runtime/python/python.exe"){
        if(PythonReady $candidate){$python=$candidate;break}
    }
    if(!$python){
        $base=$null
        $cmd=Get-Command python.exe -ErrorAction SilentlyContinue
        $registered=Get-ItemProperty 'HKCU:\Software\Python\PythonCore\3.11\InstallPath','HKLM:\Software\Python\PythonCore\3.11\InstallPath' -ErrorAction SilentlyContinue
        foreach($candidate in @($registered.ExecutablePath)+@("$env:LOCALAPPDATA/Programs/Python/Python311/python.exe","$env:ProgramFiles/Python311/python.exe",$cmd.Source)){
            if($candidate -and $candidate -notlike '*WindowsApps*' -and (PythonReady $candidate)){$base=$candidate;break}
        }
        if(!$base){
            Stage 'Загружаем Python 3.11 x64'
            $base="$store\python311\python.exe"
            SignedSetup 'https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe' 'Python Software Foundation' "/quiet InstallAllUsers=0 Include_launcher=0 Include_test=0 TargetDir=`"$store\python311`""
        }
        & $base -m venv "$store/venv"
        if($LASTEXITCODE){throw 'Не удалось создать окружение Python'}
        $python="$store/venv/Scripts/python.exe"
    }
    $probe='import webview,cv2,faster_whisper,bottle;from importlib.metadata import version;from packaging.requirements import Requirement as R;from pathlib import Path;assert all(version(r.name) in r.specifier for r in map(R,Path(\x27requirements.txt\x27).read_text().splitlines()))'
    $probe=$probe.Replace('\x27',"'")
    & $python -c $probe
    if($LASTEXITCODE){
        Stage 'Устанавливаем недостающие библиотеки'
        & $python -m pip install -r requirements.txt
        if($LASTEXITCODE){throw 'Не удалось установить библиотеки Python'}
        & $python -c $probe
        if($LASTEXITCODE){throw 'Не удалось загрузить библиотеки после установки'}
    }
    Stage 'Проверяем файлы Whisper small'
    if(Test-Path "$near/runtime/whisper-small/model.bin"){$env:CLIP_STUDIO_WHISPER_DIR="$near/runtime/whisper-small"}
    & $python prepare_model.py
    if($LASTEXITCODE){throw 'Не удалось подготовить Whisper small'}
    Stage 'Проверяем Ollama и модель Qwen'
    if(Test-Path "$near/runtime/ollama/ollama.exe"){
        $env:CUTTER_OLLAMA_EXE="$near/runtime/ollama/ollama.exe"
        $env:OLLAMA_MODELS="$near/runtime/ollama-models"
    }elseif(!(Get-Command ollama.exe -ErrorAction SilentlyContinue)){
        Stage 'Загружаем Ollama'
        SignedSetup 'https://ollama.com/download/OllamaSetup.exe' 'Ollama' '/VERYSILENT /NORESTART'
    }
    & $python check_ollama.py
    if($LASTEXITCODE){throw 'Не удалось подготовить Ollama или модель Qwen. См. startup.log'}
    if(!$CheckOnly){
        Stage 'Открываем студию'
        Start-Process (Join-Path (Split-Path $python) 'pythonw.exe') -ArgumentList 'studio.py' -WorkingDirectory $PSScriptRoot
    }
    exit 0
}catch{Stage $_.Exception.Message;exit 1}
