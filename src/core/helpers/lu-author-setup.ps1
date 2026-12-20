param([Parameter(Mandatory=$true)][string]$AuthorSetup,[Parameter(Mandatory=$true)][string]$LogPath,[Parameter(Mandatory=$true)][string]$ClientPath,[switch]$SkipMarket,[switch]$SkipFirewall,[switch]$ExistingClient)
$ErrorActionPreference='Stop'
$code=1
Start-Transcript -Path $LogPath -Force | Out-Null
try {
    $arguments=@{Mode='native'}
    if ($ExistingClient) {
        $env:EVEJS_DATABASE_CLIENT_ROOT=$ClientPath
        $arguments.SkipClient=$true
    } else {
        $arguments.ClientPath=$ClientPath
    }
    if ($SkipMarket) { $arguments.SkipMarket=$true }
    if ($SkipFirewall) { $arguments.Skip=@('firewall') }
    & $AuthorSetup @arguments
    $code=$LASTEXITCODE
    if ($null -eq $code) { $code=0 }
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    $code=1
} finally {
    Stop-Transcript | Out-Null
}
Write-Host "Setup log: $LogPath"
exit $code
