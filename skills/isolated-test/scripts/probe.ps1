# Read-only. Windows PowerShell 5.1 / pwsh 7+. No network or daemon probes.
# -Expect windows-host|windows-sandbox|hyperv|vm|L4 [-GuestId UUID] [-Workspace DIR]
# -From FILE replays facts only. A guest ID must come from the selected inventory.
[CmdletBinding()]
param(
    [string]$Expect = "",
    [string]$From = "",
    [string]$Workspace = "",
    [string]$GuestId = ""
)
$ErrorActionPreference = "Stop"
$guests = @("windows-sandbox", "hyperv", "vm")
if ($Expect -notin ($guests + @("", "windows-host", "L1", "L2", "L3", "L4"))) {
    Write-Output "bad tier"
    exit 2
}
foreach ($key in @("Expect", "From", "GuestId", "Workspace")) {
    if ($PSBoundParameters.ContainsKey($key) -and [string]::IsNullOrWhiteSpace($PSBoundParameters[$key])) {
        Write-Output "empty argument"
        exit 2
    }
}
# Reject providers and UNC before calling filesystem APIs. Never follow reparse points.
function Resolve-LocalInput([string]$Path) {
    $native = [Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT
    if ($Path -match '^[\\/]{2}|[\x00-\x1f]' -or
        ($Path.Contains(':') -and (-not $native -or $Path -notmatch '^[a-z]:[\\/][^:]*$'))) {
        throw "local filesystem path required"
    }
    if (-not [IO.Path]::IsPathRooted($Path)) {
        if ($PWD.Provider.Name -ne "FileSystem") { throw "local path required" }
        $Path = [IO.Path]::Combine($PWD.ProviderPath, $Path)
    }
    if ($native -and $Path -notmatch '^[a-z]:[\\/][^:]*$') { throw "drive path required" }
    $full = [IO.Path]::GetFullPath($Path)
    $root = [IO.Path]::GetPathRoot($full)
    if ($native -and [IO.DriveInfo]::new($root).DriveType -notin @("Fixed", "Ram")) {
        throw "local drive required"
    }
    $part = $root
    foreach ($name in $full.Substring($root.Length).Split([IO.Path]::DirectorySeparatorChar)) {
        if (-not $name) { continue }
        $part = [IO.Path]::Combine($part, $name)
        if ([IO.File]::GetAttributes($part) -band [IO.FileAttributes]::ReparsePoint) {
            throw "reparse point refused"
        }
    }
    return $full
}

$kv = @{}
$fields = @("platform", "env", "kernel_release", "build", "home", "home_writable", "workspace", "egress")
if ($From) {
    Write-Output "source=replay"
    try {
        $local = Resolve-LocalInput $From
        if (-not [IO.File]::Exists($local)) { throw "file required" }
        foreach ($line in [IO.File]::ReadLines($local)) {
            $pair = $line -split "=", 2
            if ($pair.Count -ne 2 -or $pair[0] -notin ($fields + @("guest_id"))) { continue }
            if ($kv.ContainsKey($pair[0])) { throw "duplicate key" }
            $kv[$pair[0]] = $pair[1]
        }
    } catch {
        Write-Output "invalid replay"
        exit 2
    }
} else {
    if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
        Write-Output "native Windows required"
        exit 2
    }
    Write-Output "source=live"
    $kv.platform = "windows"
    $kv.kernel_release = [Environment]::OSVersion.Version.ToString()
    $kv.build = [Environment]::OSVersion.Version.Build
    $kv.env = "unknown"
    $kv.home = "unknown"
    $kv.workspace = "unknown"
    try {
        if ($env:USERPROFILE -and [IO.Directory]::Exists((Resolve-LocalInput $env:USERPROFILE))) {
            $kv.home = "present"
        }
    } catch { $kv.home = "unknown" }
    try {
        $dir = if ($Workspace) { $Workspace } else { "C:\workspace" }
        $kv.workspace = if ([IO.Directory]::Exists((Resolve-LocalInput $dir))) { "present" } else { "absent" }
    } catch { $kv.workspace = "unknown" }
    try {
        $cs = Get-CimInstance -ClassName Win32_ComputerSystem -OperationTimeoutSec 5 -ErrorAction Stop
        $model = [string]$cs.Model
        $vendor = [string]$cs.Manufacturer
        if ($env:CONTAINER_SANDBOX_MOUNT_POINT) {
            $kv.env = "windows-container"
        } elseif ($model -match "Windows Sandbox" -or
            ($env:USERNAME -eq "WDAGUtilityAccount" -and $vendor -match "Microsoft" -and $model -match "Virtual Machine")) {
            $kv.env = "windows-sandbox"
        } elseif ($vendor -match "Microsoft" -and $model -match "Virtual Machine") {
            $kv.env = "hyperv"
        } elseif ("$vendor $model" -match "Virtual Machine|VMware|VirtualBox|QEMU|KVM") {
            $kv.env = "vm"
        } elseif ($vendor -and $model) {
            $kv.env = "windows-host"
        }
        if ($GuestId -and $kv.env -in $guests) {
            $product = Get-CimInstance -ClassName Win32_ComputerSystemProduct -OperationTimeoutSec 5 -ErrorAction Stop
            $kv.guest_id = [string]$product.UUID
        }
    } catch { $kv.env = "unknown" }
}
foreach ($key in $fields) {
    $value = [string]$kv[$key]
    if ($key -eq "home" -and $value -match "^[a-z]:\\") { $value = "present" }
    if ($value -notmatch "\A[a-z0-9_.+-]+\z") { $value = "unknown" }
    Write-Output ("{0}={1}" -f $key, $value)
}
if (-not $Expect) { exit 0 }
$ok = $kv.platform -eq "windows"
if ($Expect -eq "windows-host") {
    $ok = $ok -and $kv.env -eq "windows-host" -and -not $GuestId
} else {
    $ok = $ok -and $kv.env -in $guests -and ($Expect -eq "L4" -or $Expect -eq $kv.env)
    if ($GuestId -notmatch "\A[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}\z" -or
        $GuestId -in @("00000000-0000-0000-0000-000000000000", "ffffffff-ffff-ffff-ffff-ffffffffffff") -or
        $GuestId -ne $kv.guest_id) {
        Write-Output "assert: guest identity unverified FAIL"
        $ok = $false
    }
}
if ($Workspace -and $kv.workspace -ne "present") {
    Write-Output "assert: workspace=present FAIL"
    $ok = $false
}
if ($ok) { Write-Output "RESULT=PASS tier=$Expect"; exit 0 }
Write-Output "RESULT=FAIL tier=$Expect"
exit 1
