param([Parameter(Mandatory=$true)][string]$InnoCompiler)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$root=$PSScriptRoot
if(-not (Test-Path -LiteralPath $InnoCompiler)){throw 'Specify an installed Inno Setup 6 ISCC.exe'}
if(-not(Test-Path "$root\.venv\Scripts\python.exe")){
    py -3.11 -m venv "$root\.venv"
    if($LASTEXITCODE -ne 0){throw 'Python 3.11 x64 is required for building'}
}
$python="$root\.venv\Scripts\python.exe"
& $python -m pip install -r "$root\requirements-build.txt"
if($LASTEXITCODE -ne 0){throw 'Dependency installation failed'}
$vendor="$root\vendor\vdd.zip"
if((Get-FileHash -LiteralPath $vendor).Hash -ne '9238068C6288E05445381E7BFB111D71E1A554D44F5F9293D5156D181C83C066'){throw 'Driver archive hash mismatch'}
$build="$root\build-tools"
$overlay="$build\overlay\windows_capture"
New-Item -ItemType Directory -Path $overlay -Force|Out-Null
$site="$root\.venv\Lib\site-packages"
$v="$site\windows_capture"
$s=[IO.File]::ReadAllText("$v\__init__.py")
if(-not $s.Contains('import cv2') -or -not $s.Contains('cv2.imwrite')){throw 'Unexpected windows-capture wrapper'}
# MIT wrapper: lazy-load OpenCV only for its unneeded file-export functions.
$s=$s.Replace(('import cv2'+[char]10),'').Replace(('import cv2'+[char]13+[char]10),'').Replace('        cv2.imwrite',('        import cv2'+[char]10+'        cv2.imwrite'))
[IO.File]::WriteAllText("$overlay\__init__.py",$s,[Text.UTF8Encoding]::new($false))
Copy-Item -LiteralPath "$v\windows_capture.pyd" -Destination $overlay -Force
$dest="$build\runtime-notices"
New-Item -ItemType Directory -Path $dest -Force|Out-Null
Copy-Item "$root\licenses\*" -Destination $dest -Force
$csc="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
& $csc /nologo /target:exe /platform:x64 /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll /r:System.Xml.dll "/out:$build\DriverSetup.exe" "$root\DriverSetup.cs"
if($LASTEXITCODE -ne 0){throw 'Driver helper compilation failed'}
& $python -m PyInstaller --noconfirm --onedir --windowed --name JieMirror --paths "$build\overlay" --hidden-import windows_capture.windows_capture --exclude-module cv2 --exclude-module tkinter --distpath "$build\dist" --workpath "$build\work" --specpath $build "$root\JieMirror.py"
if($LASTEXITCODE -ne 0){throw 'Bundle failed'}
& $InnoCompiler "$root\JieCrop.iss"
if($LASTEXITCODE -ne 0){throw 'Installer build failed'}
Write-Host "Installer: $build\release\JieCrop-Mirror-Setup-1.4.0-x64.exe"
