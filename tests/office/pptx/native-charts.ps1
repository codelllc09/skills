#requires -Version 7.2
# Test fixtures from native.py prepare only. Never activate the Excel window.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Inputs,
    [Parameter(Mandatory)][string]$OutputDirectory,
    [string]$Fixture
)

$ErrorActionPreference = 'Stop'
$session = (Get-Process -Id $PID).SessionId
if (-not $IsWindows -or $session -eq 0 -or [Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') {
    throw 'Use a signed-in Windows STA desktop session.'
}
function Test-OfficeInUse {
    (Get-Process -Name POWERPNT -ErrorAction SilentlyContinue) -or
        (Get-Process -Name EXCEL -ErrorAction SilentlyContinue | Where-Object SessionId -eq $session)
}
if (Test-OfficeInUse) { throw 'Office in use. Leave existing applications alone.' }
$cases = 'bar','combo','bubble3d','bubble','scatter','line','area','bar3d','radar','pie','doughnut','a-generated'
if ($Fixture -and $Fixture -cnotin $cases) { throw 'Unknown sample' }
$inputsPath = (Get-Item -LiteralPath $Inputs).FullName
if ($inputsPath.StartsWith('\\')) { throw 'Use only local test fixtures.' }
$outputPath = (New-Item -ItemType Directory -Path $OutputDirectory).FullName

if (-not $Fixture) {
    # A fresh process releases all Excel and PowerPoint references between fixtures.
    $rows = @(foreach ($name in $cases) {
        $folder = Join-Path $outputPath $name
        & "$PSHOME/pwsh.exe" -NoLogo -NoProfile -NonInteractive -STA -WindowStyle Hidden -File $PSCommandPath `
            -Inputs $inputsPath -OutputDirectory $folder -Fixture $name
        if ($LASTEXITCODE) { throw "Native check failed for $name" }
        $row = Get-Content -LiteralPath (Join-Path $folder 'result.json') -Raw | ConvertFrom-Json
        $row
        $limit = (Get-Date).AddSeconds(45)
        while (Test-OfficeInUse) {
            if ((Get-Date) -ge $limit) { throw 'Office still in use. Stopping before the next chart.' }
            Start-Sleep -Milliseconds 500
        }
        if (-not $row.ok) { break }
    })
    @{ results = $rows } | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $outputPath 'report.json')
    if ($rows.Count -ne $cases.Count -or $rows.Where({ -not $_.ok }).Count) { throw 'Check report.json.' }
    return
}

function Test-ChartCell($Data, $Cell, $Expected, $Write, $Size) {
    if ($Data.IsLinked) { throw 'Linked workbook' }
    $book = $null
    try {
        # Some builds require Activate(). Decline that path to keep the desktop quiet.
        $book = $Data.Workbook
        if (-not $book -or $book.Application.Visible -or $book.Application.Workbooks.Count -ne 1 -or
            $book.Sheets.Count -ne 1 -or $book.Worksheets.Item(1).Name -ne 'Sheet1') {
            throw 'Expected one hidden fixture workbook.'
        }
        $sheet = $book.Worksheets.Item(1)
        if ($sheet.Range($Cell).Value2 -ne $Expected -or ($Size -and $sheet.Range('C5').Value2 -ne $Size)) {
            throw 'Unexpected workbook contents'
        }
        $version = $book.Application.Version
        if ($Write) {
            $sheet.Range($Cell).Value2 = 29.0
            if ($Size) { $sheet.Range('C5').Value2 = 35.0 }
        }
        $book.Close([bool]$Write)
        $book = $null
        $version
    } finally {
        if ($book) { $book.Close($false) }
    }
}

function Test-ChartEdit($App, $Name) {
    $src = Join-Path $inputsPath "$Name.pptx"
    $dst = Join-Path $outputPath "$Name.pptx"
    $hash = (Get-FileHash -LiteralPath $src).Hash
    $series = if ($Name -eq 'combo') { 2 } else { 1 }
    $cell = if ($series -eq 2) { 'C5' } else { 'B5' }
    $old = if ($Name -eq 'a-generated') { 2.5 }
           elseif ($Name -in 'combo','scatter','bubble','bubble3d') { 17 } else { 24 }
    $size = if ($Name -eq 'bubble3d') { 30 } else { 0 }
    $row = [ordered]@{ name = $Name; cell = $cell; before = $old; ok = $false }
    $deck = $null
    try {
        foreach ($stage in 'edit','reopen') {
            $editing = $stage -eq 'edit'
            # Untitled copy for the write. OpenAndRepair and WithWindow are both off.
            if ($editing) { $deck = $App.Presentations.Open2007($src, -1, -1, 0, 0) }
            else { $deck = $App.Presentations.Open2007($dst, -1, 0, 0, 0) }
            if ($deck.Windows.Count -or $deck.Slides.Count -ne 1) { throw 'Unexpected deck' }
            $page = $deck.Slides.Item(1)
            $plots = @($page.Shapes | Where-Object HasChart -eq -1)
            if ($plots.Count -ne 1) { throw 'Expected one chart' }
            $chart = $plots[0].Chart
            # Read the cache before touching the workbook. Opening it may refresh stale data.
            $values = @($chart.SeriesCollection($series).Values)
            if ($values.Count -ne 4 -or $values[-1] -ne $old) { throw 'Unexpected chart cache' }
            $page.Export((Join-Path $outputPath "$Name-$stage.png"), 'PNG', 1440, 810)
            $row.excel = Test-ChartCell $chart.ChartData $cell $old $editing $size
            if ($editing) {
                $chart.Refresh()
                $row.firstRefresh = @($chart.SeriesCollection($series).Values)[-1]
                $old = 29
                if ($size) { $size = 35 }
                $null = Test-ChartCell $chart.ChartData $cell $old $false $size
                $chart.Refresh()
                if (@($chart.SeriesCollection($series).Values)[-1] -ne $old) { throw 'Cache did not refresh' }
                $deck.SaveAs($dst, 24)
            } else {
                $row.reopened = $values[-1]
            }
            $deck.Saved = -1
            $deck.Close()
            $deck = $null
        }
        $row.ok = $true
    } catch {
        $row.stage = $stage
        $row.error = $_.Exception.Message
    } finally {
        if ($deck) { $deck.Saved = -1; $deck.Close() }
        $row.sourceIntact = (Get-FileHash -LiteralPath $src).Hash -eq $hash
        if (-not $row.sourceIntact) { $row.ok = $false }
    }
    $row
}

$app = $alerts = $security = $null
try {
    $app = New-Object -ComObject PowerPoint.Application
    if ($app.Presentations.Count) { throw 'Unexpected presentation' }
    $alerts = $app.DisplayAlerts
    $security = $app.AutomationSecurity
    $app.DisplayAlerts = 1
    $app.AutomationSecurity = 3
    $row = Test-ChartEdit $app $Fixture
    $row.application = $app.Name
    $row.version = $app.Version
    $row.build = $app.Build
    $row | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $outputPath 'result.json') -Encoding utf8
} finally {
    if ($app) {
        try {
            if ($null -ne $alerts) { $app.DisplayAlerts = $alerts }
            if ($null -ne $security) { $app.AutomationSecurity = $security }
        } finally {
            if (-not $app.Presentations.Count) { $app.Quit() }
            [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($app)
        }
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}
