$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$assets="bootstrap.ps1 check_ollama.py studio.py pipeline.py jobs.py editor.py portable.py performance.py media.py prepare_model.py requirements.txt studio.html studio.css studio.js clip-edit.js clip-look.js presets.json Manrope.ttf Manrope-LICENSE.txt cutter.ico ava.jpg".Split(" ") | ForEach-Object { "/resource:$_,$_" }
& $compiler @assets /reference:System.Drawing.dll /reference:System.Windows.Forms.dll /nologo /target:winexe /optimize+ /codepage:65001 '/out:yapvv - cutter.exe' /win32icon:cutter.ico Launcher.cs
exit $LASTEXITCODE

