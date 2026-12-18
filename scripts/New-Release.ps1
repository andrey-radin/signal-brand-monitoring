# Snapshot current workspace bytes, including staged/untracked allowlisted files.
# Does not commit, restore, install dependencies, or touch a running database.
[CmdletBinding()]
param(
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$')]
    [string]$Name = ('signal-' + (Get-Date -Format 'yyyyMMdd-HHmmss')),
    [string]$OutputDirectory = '.anchor7/releases'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$separator = [IO.Path]::DirectorySeparatorChar
$output = if ([IO.Path]::IsPathRooted($OutputDirectory)) {
    [IO.Path]::GetFullPath($OutputDirectory)
} else { [IO.Path]::GetFullPath((Join-Path $root $OutputDirectory)) }

# Exact top-level files; subtrees also require an allowed extension below.
$rootFiles = @('README.md', 'AGENTS.md', 'anchor.toml', '.gitignore', 'CHANGELOG.md', 'Dockerfile',
    '.dockerignore', 'ruff.toml', 'requirements-api.txt', 'requirements-telegram.txt',
    'requirements-runtime.lock', 'requirements-dev.txt', 'serve.pyw', 'install-monitor.ps1',
    'install-backup.ps1')
$trees = @('src', 'tests', 'docs', 'anchor', 'scripts', '.github/workflows',
    'web/app', 'web/public')
$webFiles = @('web/package.json', 'web/package-lock.json', 'web/nuxt.config.ts', 'web/tsconfig.json')
$extensions = @('.py', '.pyw', '.md', '.toml', '.xml', '.json', '.ps1', '.yml', '.yaml',
    '.vue', '.ts', '.js', '.css', '.svg', '.png', '.jpg', '.jpeg', '.webp', '.ico', '.woff2')
$blocked = '(^|/)(\.git|\.venv|node_modules|\.nuxt|\.output|\.anchor7|__pycache__|dist|build|\.env[^/]*|credentials?[^/]*|secrets?[^/]*|[^/]*tokens?[^/]*|[^/]*\.session[^/]*)(/|$)|\.(db|sqlite3?|pem|key|pfx|p12)(-|\.|$)'
$historicalState = @('anchor/review.xml', 'anchor/evidence.jsonl',
    'anchor/regression.json', 'anchor/review_final.json', 'anchor/graph.json')

function Assert-NoReparse([string]$Path) {
    $cursor = $Path
    while ($cursor -and (Test-Path -LiteralPath $cursor)) {
        if ((Get-Item -Force -LiteralPath $cursor).Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "Links/junctions are not permitted: $cursor"
        }
        $parent = [IO.Directory]::GetParent($cursor)
        $cursor = if ($parent) { $parent.FullName } else { $null }
    }
}

function Get-Sha256([string]$Path) {
    # .NET instead of Get-FileHash: the Utility module may be unavailable in
    # a child Windows PowerShell process with an inherited PSModulePath.
    $bytes = [IO.File]::ReadAllBytes($Path)
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        return ([BitConverter]::ToString($sha.ComputeHash($bytes))).Replace('-', '').ToLowerInvariant()
    } finally { $sha.Dispose() }
}

# Reject output anywhere in input trees (also reject a parent of the project).
foreach ($tree in $trees) {
    $inputPath = [IO.Path]::GetFullPath((Join-Path $root $tree))
    if ($output.Equals($inputPath, [StringComparison]::OrdinalIgnoreCase) -or
        $output.StartsWith($inputPath + $separator, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Output must be outside the source allowlist: $tree"
    }
}
if ($root.Equals($output, [StringComparison]::OrdinalIgnoreCase) -or
    $root.StartsWith($output.TrimEnd('\', '/') + $separator, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Output cannot be the project root or its parent.'
}
Assert-NoReparse $root
# Check existing ancestors even when the destination itself does not exist.
$ancestor = $output
while (-not (Test-Path -LiteralPath $ancestor)) { $ancestor = [IO.Directory]::GetParent($ancestor).FullName }
Assert-NoReparse $ancestor

$files = [Collections.Generic.List[string]]::new()
function Add-Input([string]$Path, [string]$Relative) {
    Assert-NoReparse $Path
    $Relative = $Relative.Replace('\', '/')
    if ($Relative -match $blocked -or $Relative -in $historicalState) { return }
    if ($extensions -contains [IO.Path]::GetExtension($Path).ToLowerInvariant() -or $rootFiles -contains $Relative) {
        $files.Add($Relative)
    }
}
function Add-Tree([string]$Path, [string]$Relative) {
    Assert-NoReparse $Path
    foreach ($item in Get-ChildItem -Force -LiteralPath $Path) {
        # Relative names are built from the walk itself: short 8.3 root paths
        # (for example RUNNER~1) never collide with long child paths.
        $child = if ($Relative) { "$Relative/$($item.Name)" } else { $item.Name }
        if ($child -match $blocked) { continue }
        if ($item.PSIsContainer) { Add-Tree $item.FullName $child } else { Add-Input $item.FullName $child }
    }
}
foreach ($relative in ($rootFiles + $webFiles)) {
    $path = Join-Path $root $relative
    if (Test-Path -LiteralPath $path -PathType Leaf) { Add-Input $path $relative }
}
foreach ($tree in $trees) {
    $path = Join-Path $root $tree
    if (Test-Path -LiteralPath $path -PathType Container) { Add-Tree $path $tree }
}
$selected = @($files | Sort-Object -Unique)
foreach ($required in @('src/api.py', 'web/package-lock.json', 'anchor.toml', 'anchor/tests.toml', 'anchor/review-template.xml', 'scripts/New-Release.ps1')) {
    if ($selected -notcontains $required) { throw "Missing required release input: $required" }
}

$head = (& git -C $root rev-parse HEAD 2>$null)
if ($LASTEXITCODE -ne 0) { throw 'Cannot determine source Git HEAD.' }
$status = @(& git -C $root status --porcelain=v1 --untracked-files=all)
if ($LASTEXITCODE -ne 0) { throw 'Cannot determine dirty workspace state.' }
$dirty = $status.Count -gt 0
$releasePath = Join-Path $output $Name
if (Test-Path -LiteralPath $releasePath) { throw "Release already exists: $releasePath" }
[void](New-Item -ItemType Directory -Path $releasePath)
$zipPath = Join-Path $releasePath ($Name + '.zip')
$manifestPath = Join-Path $releasePath ($Name + '.manifest.json')

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$entries = [Collections.Generic.List[object]]::new()
$archive = [IO.Compression.ZipFile]::Open($zipPath, [IO.Compression.ZipArchiveMode]::Create)
try {
    foreach ($relative in $selected) {
        $path = Join-Path $root $relative
        Assert-NoReparse $path
        # One immutable byte buffer supplies both ZIP contents and digest.
        $bytes = [IO.File]::ReadAllBytes($path)
        $sha = [Security.Cryptography.SHA256]::Create()
        try { $hash = ([BitConverter]::ToString($sha.ComputeHash($bytes))).Replace('-', '').ToLowerInvariant() }
        finally { $sha.Dispose() }
        $entry = $archive.CreateEntry($relative, [IO.Compression.CompressionLevel]::Optimal)
        $stream = $entry.Open()
        try { $stream.Write($bytes, 0, $bytes.Length) } finally { $stream.Dispose() }
        $entries.Add([ordered]@{ path = $relative; sha256 = $hash; bytes = $bytes.Length })
    }
} finally { $archive.Dispose() }

# Fail rather than label a changing workspace as an atomic snapshot.
foreach ($entry in $entries) {
    if ((Get-Sha256 (Join-Path $root $entry.path)) -ne $entry.sha256) {
        throw "Source changed during snapshot; discard incomplete release and retry: $($entry.path)"
    }
}
$sourceText = (($entries | ForEach-Object { $_.sha256 + '  ' + $_.path }) -join "`n") + "`n"
$sha = [Security.Cryptography.SHA256]::Create()
try { $sourceHash = ([BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($sourceText)))).Replace('-', '').ToLowerInvariant() }
finally { $sha.Dispose() }
$manifest = [ordered]@{
    schema = 1
    created_utc = [DateTime]::UtcNow.ToString('o')
    name = $Name
    git_head = ($head -join '').Trim()
    dirty = $dirty
    snapshot_kind = $(if ($dirty) { 'dirty-workspace-snapshot' } else { 'workspace-snapshot' })
    source_sha256 = $sourceHash
    source_digest_format = 'SHA256 of UTF-8 sorted lines: file_sha256 + two spaces + relative_path + LF'
    source_policy = 'Current workspace bytes; includes staged/untracked allowlisted files; Git index-only versions are not used.'
    archive = [ordered]@{ path = ($Name + '.zip'); sha256 = (Get-Sha256 $zipPath) }
    files = @($entries.ToArray())
}
$utf8 = [Text.UTF8Encoding]::new($false)
[IO.File]::WriteAllText($manifestPath, ($manifest | ConvertTo-Json -Depth 8), $utf8)
Write-Output ([pscustomobject]@{ Event = 'release.packaged'; Archive = $zipPath; Manifest = $manifestPath; SHA256 = $manifest.archive.sha256; SourceSHA256 = $sourceHash; Dirty = $dirty; Files = $entries.Count })
