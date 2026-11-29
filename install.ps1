# Install L.E.O. on Windows with one command. In PowerShell (no administrator window needed):
#
#   irm https://raw.githubusercontent.com/albertleooonardi/L.E.O/main/install.ps1 | iex
#
# L.E.O. runs inside WSL2, the Linux that Windows runs for you, and you use it from your Windows browser at
# http://localhost:8000. This script:
#   1. When there is no WSL Linux yet, installs WSL2 with Ubuntu. Windows asks for administrator permission and may
#      want a restart; Ubuntu then asks you once for a Linux username and password. Run this command again after that.
#   2. When the Linux runs on WSL1, offers to convert it to WSL2 (files are kept): Node.js 24 cannot run on WSL1.
#   3. Then runs install.sh inside Linux, which installs everything else in your Linux home folder (~/L.E.O)
#      and offers to start L.E.O.
#
# To use a distribution other than the default one, first run:  $env:LEO_DISTRO = 'Debian'
# To install a branch other than main (to try a change first):  $env:LEO_BRANCH = 'my-branch'
# Plain ASCII on purpose: Windows PowerShell 5.1 misreads UTF-8 files that have no byte order mark.

function Get-LeoWslDistros {
    # Each installed distribution as @{Name; Default; Version}, without Docker Desktop's internal ones.
    $ErrorActionPreference = 'Continue'
    $env:WSL_UTF8 = '1'  # Otherwise wsl.exe prints UTF-16, which reads as text with NUL characters in between.
    $lines = & wsl.exe --list --verbose 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $lines) { return @() }
    $found = @()
    foreach ($line in $lines) {
        $clean = ($line -replace "`0", '').Trim()
        if ($clean -match '^(\*?)\s*(\S+)\s+(\S+)\s+(\d)$' -and $Matches[2] -ne 'NAME' -and $Matches[2] -notlike 'docker-desktop*') {
            $found += [pscustomobject]@{ Name = $Matches[2]; Default = ($Matches[1] -eq '*'); Version = [int]$Matches[4] }
        }
    }
    return $found
}

function Install-Leo {
    $ErrorActionPreference = 'Stop'
    # $env:LEO_BRANCH installs another branch, for trying a change before it is on main.
    $branch = if ($env:LEO_BRANCH) { $env:LEO_BRANCH } else { 'main' }
    if ($branch -notmatch '^[A-Za-z0-9._/-]+$') { throw "LEO_BRANCH may contain only letters, digits, and . _ / -" }
    $raw = "https://raw.githubusercontent.com/albertleooonardi/L.E.O/$branch"

    if ($PSVersionTable.PSEdition -eq 'Core' -and -not $IsWindows) {
        Write-Host 'This installer is for Windows. On macOS and Linux, run this in a terminal instead:'
        Write-Host "  curl -fsSL $raw/install.sh | bash"
        return
    }

    $os = Get-CimInstance Win32_OperatingSystem
    Write-Host "==> Detected $($os.Caption) (build $($os.BuildNumber), $env:PROCESSOR_ARCHITECTURE)"
    if ([int]$os.BuildNumber -lt 19045) {
        Write-Warning 'L.E.O. needs Windows 11, or Windows 10 22H2 (build 19045) or newer, for WSL2. Trying anyway.'
    }

    $distros = @()
    if (Get-Command wsl.exe -ErrorAction SilentlyContinue) { $distros = @(Get-LeoWslDistros) }

    if ($distros.Count -eq 0) {
        Write-Host '==> No WSL Linux found. Installing WSL2 with Ubuntu (Windows asks for administrator permission)...'
        $setup = Start-Process -FilePath 'wsl.exe' -ArgumentList '--install', '-d', 'Ubuntu' -Verb RunAs -Wait -PassThru
        if ($setup.ExitCode -ne 0) {
            throw "wsl --install failed (exit code $($setup.ExitCode)). If it mentions virtualization, turn on Intel VT-x or AMD-V (SVM) in the PC's BIOS/UEFI settings and try again."
        }
        Write-Host ''
        Write-Host 'WSL2 and Ubuntu are installed. Next:'
        Write-Host '  1. Restart the PC if Windows asked you to.'
        Write-Host '  2. Open Ubuntu from the Start menu once, and choose a Linux username and password.'
        Write-Host '  3. Run the same command again in PowerShell:'
        Write-Host "     irm $raw/install.ps1 | iex"
        return
    }

    if ($env:LEO_DISTRO) {
        $distro = $distros | Where-Object { $_.Name -eq $env:LEO_DISTRO } | Select-Object -First 1
        if (-not $distro) {
            throw "There is no WSL distribution named '$($env:LEO_DISTRO)'. Installed: $(($distros | ForEach-Object Name) -join ', ')"
        }
    } else {
        $distro = $distros | Where-Object { $_.Default } | Select-Object -First 1
        if (-not $distro) { $distro = $distros | Select-Object -First 1 }
    }
    if ($distro.Version -ne 2) {
        # Node.js 24's Linux build does not run on WSL1 ("Exec format error"), so L.E.O. needs WSL2.
        $convert = "wsl --set-version $($distro.Name) 2"
        Write-Host "==> $($distro.Name) runs on WSL1, but L.E.O. needs WSL2. Converting keeps your files: $convert"
        if ([Console]::IsInputRedirected) { throw "Convert it to WSL2 with: $convert  Then run this again." }
        $answer = Read-Host "Convert $($distro.Name) to WSL2 now? [Y/n]"
        if ($answer -match '^[Nn]') { throw "Not converted. L.E.O. needs WSL2; convert later with: $convert" }
        & wsl.exe --set-version $distro.Name 2
        if ($LASTEXITCODE -ne 0) {
            throw "Converting to WSL2 failed (exit code $LASTEXITCODE). If it mentions virtualization, turn on Intel VT-x or AMD-V (SVM) in the BIOS/UEFI settings; if it mentions a missing component, run 'wsl --install --no-distribution' as administrator, restart, and try again."
        }
        $distro.Version = 2
    }

    Write-Host "==> Installing L.E.O. inside $($distro.Name) (WSL$($distro.Version))..."
    # No double quotes in this command: Windows PowerShell 5.1 passes them to native programs incorrectly.
    $command = "if ! command -v curl >/dev/null 2>&1 || ! command -v git >/dev/null 2>&1; then sudo apt-get update && sudo apt-get install -y curl git; fi && curl -fsSL $raw/install.sh | LEO_BRANCH=$branch bash"
    & wsl.exe -d $distro.Name --cd '~' --exec bash -lc $command
    # 130: L.E.O. was started at the end of the install and then stopped with Ctrl+C.
    if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne 130) {
        throw "The install inside $($distro.Name) stopped (exit code $LASTEXITCODE). The reason is printed above."
    }
}

# Last line on purpose: a download cut short defines functions but runs nothing. A function, not the script itself,
# so that "irm ... | iex" never closes the PowerShell window on an error.
Install-Leo
