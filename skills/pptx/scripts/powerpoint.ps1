#requires -Version 7.2
# Native acceptance for trusted local presentations. Never attach to a user's deck.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string[]]$Source,
    [Parameter(Mandatory)][string]$OutputDirectory,
    [switch]$Preview,
    [switch]$PreviewOnly,
    [ValidateNotNullOrEmpty()][string]$Slides,
    [switch]$CheckText,
    [switch]$CheckConnectors
)

$ErrorActionPreference = 'Stop'
if ($Slides -and -not $PreviewOnly) { throw '-Slides requires -PreviewOnly.' }
if ($PreviewOnly) {
    if ($CheckText -or $CheckConnectors) { throw 'Use the full round trip for object checks.' }
    $Preview = $true
}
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

function Read-TextBounds($Page) {
    $checked = 0
    $review = @(
        for ($j = 1; $j -le $Page.Shapes.Count; $j++) {
            $shape = $Page.Shapes.Item($j)
            if ($shape.Visible -ne -1 -or $shape.Type -eq 6 -or $shape.Rotation -ne 0 -or
                $shape.HasTextFrame -ne -1 -or $shape.TextFrame.HasText -ne -1 -or
                $shape.TextFrame.Orientation -ne 1) { continue }
            $checked++
            $range = $shape.TextFrame.TextRange
            $edges = [ordered]@{
                left = $shape.Left - $range.BoundLeft
                top = $shape.Top - $range.BoundTop
                right = $range.BoundLeft + $range.BoundWidth - $shape.Left - $shape.Width
                bottom = $range.BoundTop + $range.BoundHeight - $shape.Top - $shape.Height
            }
            # Small glyph overhangs are normal. Report larger ones for visual review.
            $excess = [ordered]@{}
            foreach ($edge in $edges.Keys) {
                if ($edges[$edge] -gt 2) { $excess[$edge] = [math]::Round($edges[$edge], 2) }
            }
            if ($excess.Count) { [ordered]@{ id = $shape.Id; excessPt = $excess } }
        }
    )
    [ordered]@{ checked = $checked; review = $review }
}

function Read-DeckState($Deck, $ImageFolder) {
    $selected = @{}
    if ($Slides) {
        foreach ($spec in $Slides.Split(',')) {
            if ($spec.Trim() -notmatch '^([1-9][0-9]*)(?:-([1-9][0-9]*))?$') {
                throw 'Use one-based slide positions such as 1,3-5.'
            }
            $start = [int]$Matches[1]
            $end = if ($Matches[2]) { [int]$Matches[2] } else { $start }
            if ($end -lt $start -or $end -gt $Deck.Slides.Count) { throw 'Slide out of range.' }
            for ($i = $start; $i -le $end; $i++) { $selected[$i] = $true }
        }
    }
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
            if ($Preview -and (-not $Slides -or $selected[$i])) {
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

function Test-NodeMove($Line, $Node) {
    $x = $Node.Left
    $y = $Node.Top
    $bounds = $Line.Left, $Line.Top, $Line.Width, $Line.Height
    try {
        $Node.IncrementLeft(9)
        $Node.IncrementTop(5)
        $c = $Line.ConnectorFormat
        if (-not ($c.BeginConnected -and $c.EndConnected)) { return $false }
        $after = $Line.Left, $Line.Top, $Line.Width, $Line.Height
        for ($i = 0; $i -lt $bounds.Count; $i++) {
            if ([math]::Abs($after[$i] - $bounds[$i]) -gt 0.01) { return $true }
        }
        return $false
    } finally {
        $Node.Left = $x
        $Node.Top = $y
    }
}

function Read-Connectors($Deck, $Unbound) {
    for ($i = 1; $i -le $Deck.Slides.Count; $i++) {
        $shapes = $Deck.Slides.Item($i).Shapes
        for ($j = 1; $j -le $shapes.Count; $j++) {
            $line = $shapes.Item($j)
            if ($line.Connector -ne -1) { continue }
            $c = $line.ConnectorFormat
            if (-not ($c.BeginConnected -or $c.EndConnected)) {
                # Plain separators are also connector shapes. Keep them visible for review.
                $Unbound.Add([ordered]@{ slide = $i; id = $line.Id })
                continue
            }
            if (-not ($c.BeginConnected -and $c.EndConnected)) {
                throw "Slide $i connector $($line.Id) has a free end."
            }
            $a = $c.BeginConnectedShape
            $b = $c.EndConnectedShape
            $edge = [ordered]@{ slide = $i; id = $line.Id; start = $a.Id; end = $b.Id
                startSite = $c.BeginConnectionSite; endSite = $c.EndConnectionSite
                startMoved = Test-NodeMove $line $a
                endMoved = Test-NodeMove $line $b }
            $edge.attached = $c.BeginConnected -and $c.EndConnected -and
                $c.BeginConnectedShape.Id -eq $edge.start -and $c.EndConnectedShape.Id -eq $edge.end
            $edge
        }
    }
}

function Test-DeckRoundTrip($App, $File) {
    $out = Join-Path $folder $File.Name
    $original = (Get-FileHash -LiteralPath $File.FullName).Hash
    $result = [ordered]@{ file = $File.Name; sourceSha256 = $original; ok = $false }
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
            if ($CheckText) {
                # Keep layout diagnostics separate from the read/save integrity result.
                if ($phase -eq 'before') { $result.textBounds = [ordered]@{} }
                $result.textBounds[$phase] = @(
                    for ($i = 1; $i -le $deck.Slides.Count; $i++) {
                        $bounds = Read-TextBounds $deck.Slides.Item($i)
                        $bounds.slide = $i
                        $bounds
                    }
                )
            }
            if ($phase -eq 'before' -and -not $PreviewOnly) {
                $stage = 'save'
                $deck.SaveAs($out, 24) # ppSaveAsOpenXMLPresentation
            } elseif ($CheckConnectors) {
                $stage = 'move connector ends'
                $copyHash = (Get-FileHash -LiteralPath $out).Hash
                try {
                    $result.unbound = [Collections.Generic.List[object]]::new()
                    $result.connectors = @(Read-Connectors $deck $result.unbound)
                } finally {
                    # Discard edits to the reopened read-only copy.
                    $deck.Saved = -1
                }
                if (-not $result.connectors.Count -or $result.connectors.Where({
                    -not ($_.startMoved -and $_.endMoved -and $_.attached)
                }).Count) { throw 'Missing or unresponsive connectors.' }
            }
            $stage = "close $phase"
            $deck.Close()
            [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($deck)
            $deck = $null
            if ($PreviewOnly) { break }
        }
        if ($CheckConnectors -and $copyHash -ne (Get-FileHash -LiteralPath $out).Hash) {
            throw 'The move test changed the saved copy.'
        }
        $result.unstable = @(
            foreach ($state in $result.before, $result.after) {
                foreach ($page in $state.pages) { if ($page.unstable) { $page.id } }
            }
        )
        $result.ok = $result.unstable.Count -eq 0 -and ($PreviewOnly -or
                     ($result.before | ConvertTo-Json -Compress -Depth 8) -ceq
                     ($result.after | ConvertTo-Json -Compress -Depth 8))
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
$alerts = $null
try {
    $app = New-Object -ComObject PowerPoint.Application
    if ($app.Presentations.Count -ne 0) { throw 'Unexpected open presentations.' }
    $security = $app.AutomationSecurity
    $app.AutomationSecurity = 3 # msoAutomationSecurityForceDisable
    $alerts = $app.DisplayAlerts
    $app.DisplayAlerts = 1 # ppAlertsNone
    $report = [ordered]@{ application = $app.Name; version = $app.Version; build = $app.Build
        preview = [bool]$Preview; roundTrip = -not $PreviewOnly
        results = @(foreach ($file in $files) { Test-DeckRoundTrip $app $file }) }
    $json = $report | ConvertTo-Json -Depth 10
    $json | Set-Content -LiteralPath (Join-Path $folder 'report.json') -Encoding utf8
    $json
} finally {
    if ($app) {
        try {
            if ($null -ne $alerts) { $app.DisplayAlerts = $alerts }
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
