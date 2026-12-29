#requires -Version 7.2
# Native acceptance for trusted local presentations. Never attach to a user's deck.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string[]]$Source,
    [Parameter(Mandatory)][string]$OutputDirectory,
    [switch]$Preview
)

$ErrorActionPreference = 'Stop'
if (-not $IsWindows -or (Get-Process -Id $PID).SessionId -eq 0) {
    throw 'Run in a signed-in Windows desktop session with Microsoft PowerPoint.'
}
if (Get-Process -Name POWERPNT -ErrorAction SilentlyContinue) {
    throw 'PowerPoint is already running. Retry when it is idle and closed.'
}
$files = foreach ($path in $Source) {
    $file = Get-Item -LiteralPath $path
    if ($file.PSIsContainer -or $file.Extension -ne '.pptx' -or $file.FullName.StartsWith('\\')) {
        throw 'Expected a trusted local .pptx file.'
    }
    $file
}
if (-not $files -or @($files.Name | Sort-Object -Unique).Count -ne $Source.Count) {
    throw 'Use distinct input file names.'
}
$folder = (New-Item -ItemType Directory -Path $OutputDirectory).FullName

function Read-DeckState($Deck, $ImageFolder) {
    $groups = @(
        for ($i = 1; $i -le $Deck.SectionProperties.Count; $i++) {
            [ordered]@{ name = $Deck.SectionProperties.Name($i)
                first = $Deck.SectionProperties.FirstSlide($i)
                count = $Deck.SectionProperties.SlidesCount($i) }
        }
    )
    if ($Preview) {
        $null = New-Item -ItemType Directory -Path $ImageFolder
        $height = [int](1440 * $Deck.PageSetup.SlideHeight / $Deck.PageSetup.SlideWidth)
    }
    $pages = @(
        for ($i = 1; $i -le $Deck.Slides.Count; $i++) {
            $page = $Deck.Slides.Item($i)
            $state = [ordered]@{ id = $page.SlideID; number = $page.SlideNumber
                hidden = [bool]$page.SlideShowTransition.Hidden; shapes = $page.Shapes.Count }
            if ($Preview) {
                $image = Join-Path $ImageFolder "slide-$i.png"
                $initial = Join-Path $ImageFolder "slide-$i-first.png"
                $page.Export($initial, 'PNG', 1440, $height)
                $page.Export($image, 'PNG', 1440, $height)
                $state.png = (Get-FileHash -LiteralPath $image -Algorithm SHA256).Hash
                if ((Get-FileHash -LiteralPath $initial -Algorithm SHA256).Hash -eq $state.png) {
                    Remove-Item -LiteralPath $initial
                } else {
                    $state.unstable = $true
                }
            }
            $state
        }
    )
    [ordered]@{ masters = $Deck.Designs.Count; first = $Deck.PageSetup.FirstSlideNumber
        sections = $groups; pages = $pages }
}

function Test-DeckRoundTrip($App, $File) {
    $out = Join-Path $folder $File.Name
    $original = (Get-FileHash -LiteralPath $File.FullName).Hash
    $result = [ordered]@{ file = $File.Name; ok = $false }
    $deck = $null
    try {
        foreach ($phase in 'before', 'after') {
            $path = if ($phase -eq 'before') { $File.FullName } else { $out }
            $stage = "open $phase"
            # ReadOnly, Untitled, WithWindow, OpenAndRepair. No requested repair.
            $deck = $App.Presentations.Open2007($path, -1, 0, 0, 0)
            if (-not $deck.ReadOnly) { throw 'Expected a read-only presentation.' }
            $stage = "inspect $phase"
            $result[$phase] = Read-DeckState $deck (Join-Path $folder ($File.BaseName + ".$phase"))
            if ($phase -eq 'before') {
                $stage = 'save'
                $deck.SaveAs($out, 24) # ppSaveAsOpenXMLPresentation
            }
            $stage = "close $phase"
            $deck.Close()
            [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($deck)
            $deck = $null
        }
        $result.unstable = @(
            foreach ($state in $result.before, $result.after) {
                foreach ($page in $state.pages) { if ($page.unstable) { $page.id } }
            }
        )
        $result.ok = $result.unstable.Count -eq 0 -and
                     ($result.before | ConvertTo-Json -Compress -Depth 8) -ceq
                     ($result.after | ConvertTo-Json -Compress -Depth 8)
    } catch {
        $result.stage = $stage
        $result.error = $_.Exception.Message
    } finally {
        if ($deck) { $deck.Close() }
        $result.sourceIntact = $original -eq (Get-FileHash -LiteralPath $File.FullName).Hash
        if (-not $result.sourceIntact) { $result.ok = $false }
    }
    $result
}

$app = $null
$security = $null
try {
    $app = New-Object -ComObject PowerPoint.Application
    if ($app.Presentations.Count -ne 0) { throw 'Unexpected open presentations.' }
    $security = $app.AutomationSecurity
    $app.AutomationSecurity = 3 # msoAutomationSecurityForceDisable
    $report = [ordered]@{ application = $app.Name; version = $app.Version; build = $app.Build
        preview = [bool]$Preview; results = @(foreach ($file in $files) { Test-DeckRoundTrip $app $file }) }
    $json = $report | ConvertTo-Json -Depth 10
    $json | Set-Content -LiteralPath (Join-Path $folder 'report.json') -Encoding utf8
    $json
} finally {
    if ($app) {
        try {
            if ($null -ne $security) { $app.AutomationSecurity = $security }
        } finally {
            if ($app.Presentations.Count -eq 0) { $app.Quit() }
            [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($app)
        }
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}
if ($report.results.Where({ -not $_.ok }).Count) { throw 'Review the failed cases in report.json.' }
