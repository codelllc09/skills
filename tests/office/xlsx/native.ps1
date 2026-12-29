# Invoked only by native.py in its private fixture directory.
param([Parameter(Mandatory)][string] $Digest)
$ErrorActionPreference = "Stop"
if ($env:OS -ne "Windows_NT") { Write-Output "SKIP: Windows Excel required"; exit 77 }
$fixture = Join-Path (Get-Location).Path "fixture.xlsx"
$saved = Join-Path (Get-Location).Path "roundtrip.xlsx"
if ((Get-FileHash -LiteralPath $fixture -Algorithm SHA256).Hash -ne $Digest -or (Test-Path -LiteralPath $saved)) {
    throw "Unexpected fixture or existing output"
}
$type = [type]::GetTypeFromProgID("Excel.Application")
if (-not $type) { Write-Output "SKIP: Excel is unavailable"; exit 77 }
$excel = [Activator]::CreateInstance($type)
$workbook = $null
$sheet = $null
$books = $null
try {
    $books = $excel.Workbooks
    if ($books.Count -ne 0) { throw "Expected a fresh Excel instance" }
    $security = $excel.AutomationSecurity
    $events = $excel.EnableEvents
    $excel.AutomationSecurity = 3
    $excel.EnableEvents = $false
    # No external updates, read-only, normal load. Do not request repair.
    $workbook = $books.Open($fixture, 0, $true)
    $sheet = $workbook.Worksheets.Item(1)
    $excel.CalculateFullRebuild()
    if ($sheet.Range("F2").Value2 -ne 36 -or $sheet.Range("F3").Value2 -ne 12) {
        throw "Initial results differ"
    }
    $sheet.Range("C2").Value2 = 3.0
    $excel.CalculateFullRebuild()
    $workbook.SaveCopyAs($saved)
    $sheet = $null
    $workbook.Close($false)
    $workbook = $null
    $workbook = $books.Open($saved, 0, $true)
    $sheet = $workbook.Worksheets.Item(1)
    if ($sheet.Range("F2").Value2 -ne 54 -or $sheet.Range("F3").Value2 -ne 18 -or
        -not $sheet.Range("D2").Font.Bold -or $sheet.ChartObjects().Count -ne 1) {
        throw "Reopened copy differs"
    }
    Write-Output ("Excel {0} build {1}: full calculation and reopen OK" -f $excel.Version, $excel.Build)
}
finally {
    $sheet = $null
    try {
        if ($workbook) { $workbook.Close($false) }
    }
    finally {
        if ($null -ne $security) { $excel.AutomationSecurity = $security }
        if ($null -ne $events) { $excel.EnableEvents = $events }
        if ($null -ne $books -and $books.Count -eq 0) { $excel.Quit() }
        $workbook = $null
        $books = $null
        [void][System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($excel)
    }
}
