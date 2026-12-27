# Jaźń operator setup. All package mutations are delegated to Dependency Studio.
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet("gui", "doctor", "wizard", "install", "extend", "repair", "verify", "venv", "preflight", "online")]
    [string]$Mode = "doctor",
    [string[]]$Profile = @(),
    [string]$Bundle = "",
    [switch]$Online,
    [ValidateSet("project", "managed")]
    [string]$Layout = "project",
    [switch]$Yes,
    [switch]$Json
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
# Probe actual executables, never invoke a Store alias or an auto-installing launcher.
function Find-JaznPython {
    $paths = @()
    # No automatic interpreter installation or cmd wrappers during discovery.
    if ($env:PYTHON) {
        if (![IO.Path]::IsPathRooted($env:PYTHON) -or !(Test-Path -LiteralPath $env:PYTHON -PathType Leaf)) {
            throw 'PYTHON musi wskazywac pelna sciezke do python.exe.'
        }
        $paths += (Get-Item -LiteralPath $env:PYTHON).FullName
    } elseif ($env:pythonLocation) {
        # An explicitly selected toolchain must not silently change versions.
        if (![IO.Path]::IsPathRooted($env:pythonLocation)) {
            throw 'pythonLocation musi wskazywac pelny katalog Pythona.'
        }
        $paths += Join-Path -Path $env:pythonLocation -ChildPath 'python.exe'
    } else {
        foreach ($v in '3.14','3.13','3.12') {
            $digits = $v.Replace('.', '')
            foreach ($key in 'HKCU:', 'HKLM:') {
                $reg = Get-Item -LiteralPath "$key\Software\Python\PythonCore\$v\InstallPath" -ErrorAction SilentlyContinue
                if ($reg) {
                    $exe = $reg.GetValue('ExecutablePath')
                    if ($exe) { $paths += $exe }
                    elseif ($reg.GetValue('')) { $paths += Join-Path ($reg.GetValue('')) 'python.exe' }
                }
            }
            $paths += "$env:LOCALAPPDATA\Programs\Python\Python$digits\python.exe"
            $paths += "$env:LOCALAPPDATA\Python\pythoncore-$v-64\python.exe"
            $paths += "$env:ProgramFiles\Python$digits\python.exe"
        }
        $paths += (Get-Command python.exe -CommandType Application -All -ErrorAction SilentlyContinue).Source
    }
    foreach ($candidate in ($paths | Select-Object -Unique)) {
        if (!$candidate -or ![IO.Path]::IsPathRooted($candidate)) { continue }
        $candidate = [IO.Path]::GetFullPath($candidate)
        if ([IO.Path]::GetFileName($candidate) -ne 'python.exe' -or $candidate.StartsWith($Root + '\', [StringComparison]::OrdinalIgnoreCase) -or $candidate -match '\\(WindowsApps|PyManager)\\' -or
            !(Test-Path -LiteralPath $candidate -PathType Leaf)) { continue }
        $probe = 'import sys,platform,struct;sys.exit(0 if sys.implementation.name=="cpython" and (3,12)<=sys.version_info[:2]<=(3,14) and struct.calcsize("P")==8 and platform.machine().lower() in ("amd64","x86_64") else 1)'
        if ($Mode -eq 'gui') { $probe = 'import tkinter,venv,ensurepip;tkinter.Tcl();' + $probe }
        & $candidate -I -S -c ($probe.Replace('"', "'")) 2>$null
        if ($LASTEXITCODE -ne 0) { continue }
        if ($Mode -in 'gui','online','wizard' -or $Online) {
            & $candidate -I -c 'import pip' 2>$null
            if ($LASTEXITCODE -ne 0) { continue }
        }
        return $candidate
    }
}
$Python = Find-JaznPython
if (!$Python -and $Mode -eq 'gui' -and !$env:PYTHON -and !$env:pythonLocation) {
    Add-Type -AssemblyName System.Windows.Forms
    $answer = [System.Windows.Forms.MessageBox]::Show('Brak zgodnego Python x64 z Tk, venv i pip. Pobrac i zainstalowac Python 3.14 przez WinGet?', 'Jazn', 'YesNo')
    if ($answer -eq 'Yes') {
        $winget = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\winget.exe'
        if (!(Test-Path -LiteralPath $winget -PathType Leaf)) { throw 'Brak WinGet. Zainstaluj Python 3.14 x64 z Tk z https://www.python.org/downloads/windows/' }
        & $winget install --id Python.Python.3.14 --exact --source winget --scope user --architecture x64
        if ($LASTEXITCODE -ne 0) { throw 'WinGet: instalacja Python nie powiodla sie.' }
        $Python = Find-JaznPython
    }
}
if (!$Python) { throw 'Wymagany CPython 3.12-3.14 x64 (GUI: Tk, venv, pip). Sprawdz PYTHON i pythonLocation.' }
$Entry = Join-Path $Root "tools\jazn_setup.py"

if (-not (Test-Path -LiteralPath $Entry -PathType Leaf)) {
    throw "Nie znaleziono instalatora: $Entry"
}

if ($Mode -eq "gui") {
    Push-Location -LiteralPath $Root
    try {
        & $Python -I -B -X utf8 (Join-Path $Root "install.py")
        exit $LASTEXITCODE
    } finally { Pop-Location }
}
$ArgsList = @("-E", "-s", "-X", "utf8", "-m", "tools.jazn_setup", $Mode)
foreach ($name in $Profile) {
    if (-not [string]::IsNullOrWhiteSpace($name)) {
        $ArgsList += @("--profile", $name)
    }
}
if (-not [string]::IsNullOrWhiteSpace($Bundle)) { $ArgsList += @("--bundle", $Bundle) }
if ($Online) { $ArgsList += "--online" }
$ArgsList += @("--layout", $Layout)
if ($Yes) { $ArgsList += "--yes" }
if ($Json) { $ArgsList += "--json" }

Push-Location -LiteralPath $Root
try {
    & $Python @ArgsList
    $Code = $LASTEXITCODE
    if ($null -eq $Code) { $Code = 1 }
}
finally {
    Pop-Location
}
exit $Code
