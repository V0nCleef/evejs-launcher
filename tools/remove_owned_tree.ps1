param([Parameter(Mandatory=$true)][string]$Boundary, [Parameter(Mandatory=$true)][string]$Target)
$ErrorActionPreference = 'Stop'
$boundaryPath = [IO.Path]::GetFullPath($Boundary).TrimEnd('\')
$targetPath = [IO.Path]::GetFullPath($Target)
if (-not $targetPath.StartsWith($boundaryPath + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Cleanup escaped project' }
$ancestor = $targetPath
while ($true) {
    if (Test-Path -LiteralPath $ancestor) {
        if ((Get-Item -LiteralPath $ancestor -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Redirected cleanup ancestor' }
    }
    if ($ancestor -eq $boundaryPath) { break }
    $ancestor = [IO.Path]::GetDirectoryName($ancestor)
    if (-not $ancestor) { throw 'Missing project boundary' }
}
function Remove-Ordinary([string]$Path) {
    $entry = Get-Item -LiteralPath $Path -Force
    if ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) { return }
    if ($entry -is [IO.DirectoryInfo]) {
        foreach ($child in $entry.EnumerateFileSystemInfos()) { Remove-Ordinary $child.FullName }
        if (-not $entry.EnumerateFileSystemInfos().GetEnumerator().MoveNext()) { Remove-Item -LiteralPath $entry.FullName -Force }
    } else { Remove-Item -LiteralPath $entry.FullName -Force }
}
if (Test-Path -LiteralPath $targetPath) { Remove-Ordinary $targetPath }
