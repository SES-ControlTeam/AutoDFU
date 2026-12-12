<#
AutoDFU installer for Windows. Run install.cmd (double-click or from a terminal).

  install.cmd                    install / update everything
  install.cmd -CubeIDE <dir>     use this STM32CubeIDE (the folder containing "plugins")
  install.cmd -Tray              also install the optional tray app (autodfu-tray)
  install.cmd -Uninstall         remove the CubeIDE plugin and ~/.autodfu
  install.cmd -Yes               answer yes to every question

What it does:
  1. finds Python 3.10+ (offers to install it with winget)
  2. creates ~/.autodfu/venv and installs AutoDFU into it
  3. writes ~/.autodfu/command so the CubeIDE plugin finds AutoDFU by itself
  4. builds and installs the CubeIDE plugin (CubeIDE must be closed)
  5. checks that make, the GNU Arm toolchain and STM32_Programmer_CLI are found
#>
param(
    [string]$CubeIDE,
    [switch]$Tray,
    [switch]$Uninstall,
    [switch]$Yes
)

$ErrorActionPreference = 'Stop'
$Repo = $PSScriptRoot
$Base = Join-Path $env:USERPROFILE '.autodfu'
$Venv = Join-Path $Base 'venv'
$VenvPy = Join-Path $Venv 'Scripts\python.exe'
$Cli = Join-Path $Venv 'Scripts\autodfu.exe'
$CommandFile = Join-Path $Base 'command'

function Step([string]$m) { Write-Host "==> $m" -ForegroundColor Cyan }
function Info([string]$m) { Write-Host "    $m" }
function Fail([string]$m) { Write-Host "ERROR: $m" -ForegroundColor Red; exit 1 }
function Ask([string]$q) {
    if ($Yes) { return $true }
    return (Read-Host "$q [y/N]") -match '^[yY]'
}
function Check([string]$what) {
    if ($LASTEXITCODE -ne 0) { Fail "$what failed (exit code $LASTEXITCODE)" }
}

function Test-Python([string]$exe) {
    if (-not $exe -or -not (Test-Path $exe)) { return $false }
    if ($exe -match '\\WindowsApps\\') { return $false }   # Microsoft Store stub
    & $exe -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>$null
    return $LASTEXITCODE -eq 0
}

function Find-Python {
    $candidates = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $p = & py -3 -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $p) { $candidates += $p.Trim() }
    }
    foreach ($name in 'python', 'python3') {
        $c = Get-Command $name -ErrorAction SilentlyContinue
        if ($c) { $candidates += $c.Source }
    }
    $candidates += Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe",
                                 "$env:ProgramFiles\Python3*\python.exe" -ErrorAction SilentlyContinue |
                   Sort-Object FullName -Descending | ForEach-Object FullName
    foreach ($c in $candidates) { if (Test-Python $c) { return $c } }
    return $null
}

function Wait-CubeIDEClosed {
    while (Get-Process stm32cubeide -ErrorAction SilentlyContinue) {
        Write-Host "    STM32CubeIDE is running. Close it to install the plugin." -ForegroundColor Yellow
        if ($Yes) { Fail "close STM32CubeIDE and run the installer again" }
        Read-Host "    Press Enter after closing STM32CubeIDE (Ctrl+C to stop)" | Out-Null
    }
}

$ideArgs = @()
if ($CubeIDE) { $ideArgs = @('--cubeide', $CubeIDE) }

# ------------------------------------------------------------------ uninstall
if ($Uninstall) {
    Step "Uninstalling AutoDFU"
    Wait-CubeIDEClosed
    if (Test-Path $VenvPy) {
        & $VenvPy (Join-Path $Repo 'eclipse-plugin\build.py') --uninstall @ideArgs
        if ($LASTEXITCODE -ne 0) { Info "the CubeIDE plugin was not removed (maybe it was not installed)" }
    } else {
        Info "no ~/.autodfu/venv; remove the plugin from CubeIDE with Help > About > Installation Details if needed"
    }
    if ((Test-Path $Base) -and (Ask "Delete $Base ?")) {
        Remove-Item -Recurse -Force $Base
        Info "deleted $Base"
    }
    Step "Done"
    exit 0
}

# ------------------------------------------------------------------ 1. Python
Step "Looking for Python 3.10 or newer"
$py = Find-Python
if (-not $py) {
    Info "Python 3.10+ was not found."
    if ((Get-Command winget -ErrorAction SilentlyContinue) -and (Ask "Install Python 3.12 for this user with winget?")) {
        winget install --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
        Check "winget install"
        $py = Find-Python
    }
    if (-not $py) { Fail "install Python 3.10+ from https://www.python.org/ and run the installer again" }
}
Info $py

# ------------------------------------------------------------------ 2. venv + AutoDFU
Step "Installing AutoDFU into $Venv"
if (-not (Test-Path $VenvPy)) {
    New-Item -ItemType Directory -Force $Base | Out-Null
    & $py -m venv $Venv
    Check "creating the virtual environment"
}
$extras = 'serial'
if ($Tray) { $extras = 'serial,tray' }
& $VenvPy -m pip install --quiet --disable-pip-version-check --upgrade "$Repo[$extras]"
Check "pip install"
Info (& $Cli --version)

# ------------------------------------------------------------------ 3. link for the plugin
Step "Linking the CubeIDE plugin to AutoDFU"
[System.IO.File]::WriteAllText($CommandFile, "$Cli`n", (New-Object System.Text.UTF8Encoding($false)))
Info "$CommandFile -> $Cli"

# ------------------------------------------------------------------ 4. CubeIDE plugin
Step "Installing the STM32CubeIDE plugin"
Wait-CubeIDEClosed
& $VenvPy (Join-Path $Repo 'eclipse-plugin\build.py') --install @ideArgs
Check "plugin install"

# ------------------------------------------------------------------ 5. check tools
Step "Checking tools"
& $Cli doctor $env:USERPROFILE
if ($LASTEXITCODE -ne 0) {
    Write-Host "    Some tools are missing (see above). Install STM32CubeIDE / STM32CubeProgrammer." -ForegroundColor Yellow
}

Step "Done"
Info "Start STM32CubeIDE, select a project and press F10 to build and flash."
Info "Put an autodfu.json in the project folder for board settings (see README)."
if ($Tray) { Info "Tray app: $(Join-Path $Venv 'Scripts\autodfu-tray.exe') <project>" }
