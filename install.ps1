# Windows entry point: locate Git Bash and forward to install.sh.
# All installation logic stays in install.sh (single source of truth).
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$InstallArgs = @()
)

function Test-GitBash([string]$Candidate) {
    if (-not $Candidate -or -not (Test-Path -LiteralPath $Candidate)) { return $false }
    try {
        $ostype = & $Candidate -c 'printf %s "$OSTYPE"' 2>$null
        return ($LASTEXITCODE -eq 0 -and "$ostype" -match '^(msys|cygwin)')
    } catch {
        return $false
    }
}

function Find-GitBash {
    $candidates = New-Object System.Collections.Generic.List[string]

    if ($env:ProgramFiles) { $candidates.Add((Join-Path $env:ProgramFiles 'Git\bin\bash.exe')) }
    if (${env:ProgramFiles(x86)}) { $candidates.Add((Join-Path ${env:ProgramFiles(x86)} 'Git\bin\bash.exe')) }
    if ($env:LOCALAPPDATA) { $candidates.Add((Join-Path $env:LOCALAPPDATA 'Programs\Git\bin\bash.exe')) }

    $gitCmd = Get-Command git.exe -ErrorAction SilentlyContinue
    if ($gitCmd -and $gitCmd.Source) {
        $gitRoot = Split-Path (Split-Path $gitCmd.Source -Parent) -Parent
        if ($gitRoot) {
            $candidates.Add((Join-Path $gitRoot 'bin\bash.exe'))
            $candidates.Add((Join-Path $gitRoot 'usr\bin\bash.exe'))
        }
        # Handle shims (e.g. scoop): walk up from git --exec-path to the install root.
        $execPath = & $gitCmd.Source --exec-path 2>$null
        if ($LASTEXITCODE -eq 0 -and $execPath) {
            $dir = "$execPath"
            while ($dir -and -not (Test-Path -LiteralPath (Join-Path $dir 'bin\bash.exe'))) {
                $parent = Split-Path $dir -Parent
                if (-not $parent -or $parent -eq $dir) { $dir = $null; break }
                $dir = $parent
            }
            if ($dir) { $candidates.Add((Join-Path $dir 'bin\bash.exe')) }
        }
    }

    $bashCmd = Get-Command bash.exe -ErrorAction SilentlyContinue
    if ($bashCmd -and $bashCmd.Source) { $candidates.Add($bashCmd.Source) }

    foreach ($candidate in ($candidates | Select-Object -Unique)) {
        if (Test-GitBash $candidate) { return $candidate }
    }
    return $null
}

$bash = Find-GitBash
if (-not $bash) {
    [Console]::Error.WriteLine('install.ps1: Git Bash not found. Install Git for Windows, then re-run.')
    exit 1
}

$script = Join-Path $PSScriptRoot 'install.sh'
if (-not (Test-Path -LiteralPath $script)) {
    [Console]::Error.WriteLine("install.ps1: install.sh not found next to this script: $script")
    exit 1
}

Push-Location -LiteralPath $PSScriptRoot
try {
    if ($InstallArgs.Count -gt 0) {
        & $bash 'install.sh' @InstallArgs
    } else {
        & $bash 'install.sh'
    }
    $rc = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $rc
