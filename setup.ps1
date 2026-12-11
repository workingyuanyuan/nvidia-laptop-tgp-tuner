<#
  Fetch the two upstream tools at pinned versions into .\vendor. No Administrator rights needed.

    powershell -ExecutionPolicy Bypass -File .\setup.ps1

  * nvidia-vbios-vix-editor: the git submodule, or (for a ZIP download of this repo) the same pinned commit.
  * vbios-loader.exe: the v0.5.0 release asset, checked against the SHA256 pinned below (not against
    the release's own SHA256SUMS). To use your own build instead, set "loader" in config.json.
#>
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root      = $PSScriptRoot
$vendor    = Join-Path $root 'vendor'
$editorDir = Join-Path $vendor 'nvidia-vbios-vix-editor'
$editorCommit = '703b1239c405f7759925b1d2ce4437ba9e1b39f5'   # v0.1.51
$loaderUrl = 'https://github.com/Panchovix/nvidia-windows-vbios-vix-loader/releases/download/v0.5.0/vbios-loader.exe'
$loaderSha = '10318CF1C8E27716CEC1AB0422038D22A30BC57D3D4DE1E7022614100CDA4206'

# 1. Python 3.11+ with tkinter
$py = $null
foreach ($c in @(@('py', '-3'), @('python'))) {
    if (Get-Command $c[0] -ErrorAction SilentlyContinue) {
        & $c[0] @($c[1..9] | Where-Object { $_ }) -c "import sys, tkinter; sys.exit(sys.version_info < (3, 11))" 2>$null
        if ($LASTEXITCODE -eq 0) { $py = $c; break }
    }
}
if (-not $py) { throw 'Python 3.11 or newer with tkinter is required (python.org installer, "tcl/tk" ticked).' }
Write-Host "Python: $($py -join ' ')"

# 2. Editor at the pinned commit
if (-not (Test-Path (Join-Path $editorDir 'nvbios'))) {
    if ((Test-Path (Join-Path $root '.git')) -and (Get-Command git -ErrorAction SilentlyContinue)) {
        git -C $root submodule update --init vendor/nvidia-vbios-vix-editor
    }
}
if (-not (Test-Path (Join-Path $editorDir 'nvbios'))) {
    Write-Host "Downloading nvidia-vbios-vix-editor $editorCommit"
    $zip = Join-Path $env:TEMP "vix-editor-$editorCommit.zip"
    $tmp = Join-Path $env:TEMP "vix-editor-$editorCommit"
    Invoke-WebRequest "https://codeload.github.com/Panchovix/nvidia-vbios-vix-editor/zip/$editorCommit" -OutFile $zip -UseBasicParsing
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    Expand-Archive $zip $tmp -Force
    Remove-Item $editorDir -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force $vendor | Out-Null
    Move-Item (Join-Path $tmp "nvidia-vbios-vix-editor-$editorCommit") $editorDir
    Remove-Item $zip, $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host "Editor: $editorDir"

# 3. Loader release binary, checked against the pinned hash
$bin = Join-Path $vendor 'bin'
$exe = Join-Path $bin 'vbios-loader.exe'
New-Item -ItemType Directory -Force $bin | Out-Null
if (-not (Test-Path $exe) -or (Get-FileHash $exe -Algorithm SHA256).Hash -ne $loaderSha) {
    Write-Host "Downloading vbios-loader.exe v0.5.0"
    Invoke-WebRequest $loaderUrl -OutFile "$exe.part" -UseBasicParsing
    $h = (Get-FileHash "$exe.part" -Algorithm SHA256).Hash
    if ($h -ne $loaderSha) { Remove-Item "$exe.part"; throw "vbios-loader.exe SHA256 mismatch: $h (expected $loaderSha)" }
    Move-Item "$exe.part" $exe -Force
}
Write-Host "Loader: $exe (SHA256 OK)"
Write-Host "`nReady. Start the app with TGP-Tuner.cmd" -ForegroundColor Green
