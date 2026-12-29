# Run only on a fixture produced by native.py in a private working directory.
param(
    [Parameter(Mandatory)][ValidatePattern('^[A-Fa-f0-9]{64}$')][string]$Digest,
    [ValidatePattern('^XlsxProbe[a-f0-9]{32}$')][string]$Desktop
)
$ErrorActionPreference = "Stop"
if ($env:OS -ne "Windows_NT") { Write-Output "SKIP: Windows Excel required"; exit 77 }
$folder = (Get-Location).Path
$fixture = Join-Path $folder "fixture.xlsx"
$saved = Join-Path $folder "roundtrip.xlsx"
$report = Join-Path $folder "native.json"
if ((Get-FileHash -LiteralPath $fixture -Algorithm SHA256).Hash -ne $Digest -or
    (Test-Path -LiteralPath $saved) -or (Test-Path -LiteralPath $report)) {
    throw "Unexpected fixture or existing output"
}
$type = [type]::GetTypeFromProgID("Excel.Application")
if (-not $type) { Write-Output "SKIP: Excel is unavailable"; exit 77 }
Add-Type -Path (Join-Path $PSScriptRoot "native_desktop.cs")
if (!$Desktop) {
    $shell = if ($PSVersionTable.PSEdition -eq "Core") { "pwsh.exe" } else { "powershell.exe" }
    $rc = [ExcelDesktop]::Run((Join-Path $PSHOME $shell), $PSCommandPath, $folder, $Digest)
    if (!(Test-Path -LiteralPath $report)) { throw "No result from the isolated desktop" }
    $json = Get-Content -LiteralPath $report -Raw -Encoding UTF8
    Write-Output $json
    if ($rc -eq 0 -and !($json | ConvertFrom-Json).passed) { throw "No verified result" }
    exit $rc
}

function Get-TestExcel {
    if ([ExcelDesktop]::Current() -cne $Desktop) { throw "Wrong desktop" }
    $session = [Diagnostics.Process]::GetCurrentProcess().SessionId
    # A completed Excel process can still be enumerated while a handle is retained.
    if (Get-Process -Name EXCEL -ErrorAction SilentlyContinue | Where-Object {
        $_.SessionId -eq $session -and !$_.HasExited
    }) {
        throw "Another Excel process is running in this session"
    }
    $key = $type.GUID.ToString("B")
    $command = (Get-Item -LiteralPath "Registry::HKEY_CLASSES_ROOT\CLSID\$key\LocalServer32").GetValue("")
    if ($command -notmatch '^\s*"?([^"]+[\x5c]EXCEL\.EXE)"?') { throw "Unknown Excel server" }
    $exe = $Matches[1]
    $result.version = (Get-Item -LiteralPath $exe).VersionInfo.FileVersion
    $excelId = [ExcelDesktop]::Excel($exe, $folder, $Desktop)
    $script:owned = Get-Process -Id $excelId
    if ($owned.SessionId -ne $session) { throw "Wrong Excel session" }
    $watch = [Diagnostics.Stopwatch]::StartNew()
    do {
        if ($owned.HasExited) { throw "Excel exited before opening a document window" }
        try {
            $window = [ExcelDesktop]::Window($excelId)
            $app = $window.Application
            if ($app -and [ExcelDesktop]::Own([IntPtr]$app.Hwnd, $excelId) -and $app.Ready) {
                $result.isolated = $true
                $result.session = $session
                return $app
            }
        } catch { $lastFailure = $_.Exception.Message }
        Start-Sleep -Milliseconds 200
    } until ($watch.Elapsed.TotalSeconds -gt 25)
    throw "Cannot connect to the new Excel window. $lastFailure"
}

function Test-RoundTrip($excel) {
    $books = $excel.Workbooks
    $workbook = $null
    $security = $excel.AutomationSecurity
    $events = $excel.EnableEvents
    try {
        $excel.AutomationSecurity = 3
        $excel.EnableEvents = $false
        # Safe mode normally starts one unused blank workbook.
        if ($books.Count -eq 1) {
            $blank = $books.Item(1)
            if ($blank.Path -or !$blank.Saved) { throw "Unexpected startup document" }
            $blank.Close($false)
        }
        if ($books.Count) { throw "Unexpected startup files" }
        $workbook = $books.Open($fixture, 0, $true)
        $sheet = $workbook.Worksheets.Item(1)
        $excel.CalculateFullRebuild()
        $result.initial = @($sheet.Range("F2").Value2, $sheet.Range("F3").Value2)
        if ($result.initial[0] -ne 36 -or $result.initial[1] -ne 12) { throw "Initial results differ" }
        if ($workbook.Worksheets.Item(2).Range("B4").Value2 -ne 18) { throw "Wrong hidden input" }
        $sheet.Range("C2").Value2 = 3.0
        $excel.CalculateFullRebuild()
        $workbook.SaveCopyAs($saved)
        $workbook.Close($false)
        $workbook = $null
        $workbook = $books.Open($saved, 0, $true)
        $sheet = $workbook.Worksheets.Item(1)
        $result.reopened = @($sheet.Range("F2").Value2, $sheet.Range("F3").Value2)
        if ($result.reopened[0] -ne 54 -or $result.reopened[1] -ne 18 -or
            !$sheet.Range("D2").Font.Bold -or $sheet.ChartObjects().Count -ne 1) {
            throw "Reopened copy differs"
        }
        $result.hidden = $workbook.Worksheets.Item(2).Range("B4").Value2
        if ($result.hidden -ne 27 -or $workbook.Worksheets.Item(2).Visible -ne 0) { throw "Wrong hidden result" }
        if ($sheet.Range("H2").Characters(1,2).Font.Bold -ne $false -or
            $sheet.Range("H2").Characters(3,3).Font.Bold -ne $true -or
            $sheet.Range("H2").Characters(3,3).Font.Color -ne 13440 -or
            $sheet.Range("H3").Characters(3,2).Font.Bold -ne $true) { throw "Wrong text formatting" }
    } finally {
        try {
            if ($workbook) { $workbook.Close($false) }
        } finally {
            $excel.AutomationSecurity = $security
            $excel.EnableEvents = $events
            if ($books.Count -eq 0) { $excel.Quit() }
        }
    }
}

$result = [ordered]@{ passed = $false; isolated = $false }
try {
    $app = Get-TestExcel
    try { Test-RoundTrip $app } finally { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($app) }
    $app = $null
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
    if (!$owned.WaitForExit(12000)) { throw "Excel did not exit normally" }
    if ((Get-FileHash -LiteralPath $fixture -Algorithm SHA256).Hash -ne $Digest) { throw "Fixture changed" }
    $result.passed = $true
} catch {
    $result.failure = $_.Exception.Message
} finally {
    [IO.File]::WriteAllText($report, ($result | ConvertTo-Json -Compress))
}
if (!$result.passed) { exit 1 }
