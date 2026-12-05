param([switch]$Encryption)
$ErrorActionPreference = 'Stop'
if (-not (Get-Command py -ErrorAction SilentlyContinue) -and -not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw 'Python 3.8 or later is required. Install Python first.'
}
if ($Encryption) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 -m pip install 'pyzipper==0.4.0'
    } else {
        & python -m pip install 'pyzipper==0.4.0'
    }
    if ($LASTEXITCODE -ne 0) { throw 'Encryption dependency installation failed; existing zipit files were not changed.' }
}
$bin = Join-Path $HOME 'bin'
New-Item -ItemType Directory -Force -Path $bin | Out-Null
Copy-Item (Join-Path $PSScriptRoot 'zipit.py'), (Join-Path $PSScriptRoot 'zipit_desktop.py'), (Join-Path $PSScriptRoot 'zipit_backup.py'), (Join-Path $PSScriptRoot 'zipit.cmd') -Destination $bin
$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if (($userPath -split ';') -notcontains $bin) {
    [Environment]::SetEnvironmentVariable('Path', ("$userPath;$bin").Trim(';'), 'User')
}
if (($env:Path -split ';') -notcontains $bin) { $env:Path = "$bin;$env:Path" }
& (Join-Path $bin 'zipit.cmd') --version
if ($LASTEXITCODE -ne 0) { throw 'zipit could not run. Check your Python installation.' }
Write-Host "Installed in $bin. Run zipit --help in a new terminal."
