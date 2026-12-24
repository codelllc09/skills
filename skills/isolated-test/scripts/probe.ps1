# iso probe (Windows). Read-only; prints key=value and optional assertions.
# Usage: probe.ps1 [-Expect windows-host|windows-sandbox|hyperv|vm|L4] [-From <file>] [-Workspace <path>]
# -From reads a saved probe output and only runs assertions (for deterministic tests).
# Compatible with Windows PowerShell 5.1 and PowerShell 7+.
[CmdletBinding()]
param(
    [string]$Expect = "",
    [string]$From = "",
    [string]$Workspace = ""
)

$ErrorActionPreference = "SilentlyContinue"
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }
$fail = 0
$kv = @{}

function SetK([string]$k, $v) { $script:kv[$k] = [string]$v }
function EmitAll {
    foreach ($k in @("time", "platform", "os", "kernel_release", "build", "user", "home", "home_entries",
            "home_writable", "cwd", "workspace", "pid1", "env", "model", "manufacturer", "virtualization",
            "elevated", "wsl", "docker", "podman", "sandbox", "hyperv", "egress", "bwrap")) {
        if ($script:kv.ContainsKey($k)) { Write-Output ("{0}={1}" -f $k, $script:kv[$k]) }
    }
}
function Ok([string]$n) { Write-Output ("assert: {0} ok" -f $n) }
function Bad([string]$n, [string]$r) { Write-Output ("assert: {0} FAIL ({1})" -f $n, $r); $script:fail = 1 }

if ($From) {
    if (-not (Test-Path -LiteralPath $From)) {
        Write-Output ("cannot read: {0}" -f $From)
        exit 2
    }
    foreach ($line in Get-Content -LiteralPath $From) {
        $i = $line.IndexOf("=")
        if ($i -gt 0) { $kv[$line.Substring(0, $i)] = $line.Substring($i + 1) }
    }
} else {
    $os = Get-CimInstance -ClassName Win32_OperatingSystem
    $cs = Get-CimInstance -ClassName Win32_ComputerSystem

    $homeDir = $env:USERPROFILE
    if (-not $homeDir) { $homeDir = [Environment]::GetFolderPath("UserProfile") }
    $homeEntries = 0
    if (Test-Path -LiteralPath $homeDir) {
        $homeEntries = @(Get-ChildItem -Force -LiteralPath $homeDir).Count
    }

    SetK "time" ((Get-Date).ToString("o"))
    SetK "platform" "windows"
    SetK "os" (([string]$os.Caption) -replace "\s+", " ")
    SetK "kernel_release" ([System.Environment]::OSVersion.Version.ToString())
    SetK "build" ([string]$os.BuildNumber)
    SetK "user" ([string]$env:USERNAME)
    SetK "home" $homeDir
    SetK "home_entries" $homeEntries
    if (Test-Path -LiteralPath $homeDir) { SetK "home_writable" "yes" } else { SetK "home_writable" "no" }
    SetK "cwd" ((Get-Location).Path)
    $workspacePath = if ($Workspace) { $Workspace } else { "C:\workspace" }
    if (Test-Path -PathType Container -LiteralPath $workspacePath) { SetK "workspace" "present" } else { SetK "workspace" "absent" }
    SetK "pid1" "n/a"

    $model = [string]$cs.Model
    $vendor = [string]$cs.Manufacturer
    $envName = "windows-host"
    if ($env:CONTAINER_SANDBOX_MOUNT_POINT) {
        $envName = "windows-container"
    } elseif ($env:USERNAME -eq "WDAGUtilityAccount") {
        $envName = "windows-sandbox"
    } elseif ($model -match "Windows Sandbox") {
        $envName = "windows-sandbox"
    } elseif ($vendor -match "Microsoft" -and $model -match "Virtual Machine") {
        $envName = "hyperv"
    } elseif ($model -match "Virtual Machine|VMware|VirtualBox") {
        $envName = "vm"
    }
    SetK "env" $envName
    SetK "model" $model
    SetK "manufacturer" $vendor
    if ($cs.HypervisorPresent) { SetK "virtualization" "present" } else { SetK "virtualization" "absent" }

    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $pr = New-Object Security.Principal.WindowsPrincipal($id)
    if ($pr.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { SetK "elevated" "yes" } else { SetK "elevated" "no" }

    $wsl = "absent"
    if (Get-Command wsl.exe -ErrorAction SilentlyContinue) {
        $distros = @(wsl.exe -l -q 2>$null | ForEach-Object { ($_ -replace "`0", "").Trim() } | Where-Object { $_ })
        if ($distros.Count -gt 0) { $wsl = "ok:$($distros.Count)" } else { $wsl = "present:no-distro" }
    }
    SetK "wsl" $wsl

    $docker = "absent"
    if (Get-Command docker -ErrorAction SilentlyContinue) {
        docker version --format "{{.Server.Version}}" *> $null
        if ($LASTEXITCODE -eq 0) { $docker = "ok" } else { $docker = "daemon-down" }
    }
    SetK "docker" $docker

    $podman = "absent"
    if (Get-Command podman -ErrorAction SilentlyContinue) {
        $podman = (podman --version 2>$null)
        if (-not $podman) { $podman = "present-unavailable" }
    }
    SetK "podman" $podman

    function Get-FeatureState([string]$name) {
        $state = ""
        try {
            $f = Get-WindowsOptionalFeature -Online -FeatureName $name -ErrorAction Stop
            if ($f -and $f.State) { $state = [string]$f.State }
        } catch {
            $state = ""
        }
        if (-not $state) { return "unavailable" }
        return $state
    }
    SetK "sandbox" (Get-FeatureState "Containers-DisposableClientVM")
    SetK "hyperv" (Get-FeatureState "Microsoft-Hyper-V-All")

    $egress = "unknown"
    if (Get-Command curl.exe -ErrorAction SilentlyContinue) {
        curl.exe -m 2 -sI https://example.com *> $null
        if ($LASTEXITCODE -eq 0) { $egress = "open" } else { $egress = "blocked" }
    } else {
        try {
            Invoke-WebRequest -Uri "https://example.com" -Method Head -TimeoutSec 2 -UseBasicParsing | Out-Null
            $egress = "open"
        } catch {
            $egress = "blocked"
        }
    }
    SetK "egress" $egress
    SetK "bwrap" "absent"
}

EmitAll
if ($Expect) { Write-Output ("expect={0}" -f $Expect) }

$envName = [string]$kv["env"]
$entries = 0
[void][int]::TryParse([string]$kv["home_entries"], [ref]$entries)

switch ($Expect) {
    "" { }
    "windows-host" {
        if ($envName -eq "windows-host") { Ok "windows-host" } else { Bad "windows-host" "got $envName" }
    }
    "windows-sandbox" {
        if ($envName -eq "windows-sandbox") { Ok "windows-sandbox" } else { Bad "windows-sandbox" "got $envName" }
    }
    "hyperv" {
        if ($envName -eq "hyperv") { Ok "hyperv" } else { Bad "hyperv" "got $envName" }
    }
    "L4" {
        if ($envName -in @("windows-sandbox", "hyperv", "vm")) { Ok "L4 ($envName)" } else { Bad "L4" "got $envName" }
    }
    "L1" { Bad "L1 on Windows native" "no native L1; use WSL and probe.sh" }
    "L2" { Bad "L2 on Windows native" "no bwrap; use WSL and probe.sh" }
    "L3" { Bad "L3 on Windows native" "use WSL/container and probe.sh" }
    default {
        Write-Output ("bad tier: {0}" -f $Expect)
        exit 2
    }
}

if ($Expect -and $Workspace) {
    if ([string]$kv["workspace"] -eq "present") { Ok "$Expect workspace=present" }
    else { Bad "$Expect workspace=present" "got $([string]$kv['workspace'])" }
}

if ($Expect) {
    if ($fail -eq 0) {
        Write-Output ("RESULT=PASS tier={0}" -f $Expect)
        exit 0
    }
    Write-Output ("RESULT=FAIL tier={0}" -f $Expect)
    exit 1
}
