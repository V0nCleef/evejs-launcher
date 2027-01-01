param([Parameter(Mandatory=$true)][string]$RepoRoot,
      [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{64}$')][string]$ExpectedMarketConfig)
$ErrorActionPreference='Stop'
# Reuse the author's source digest, build/stamp and seed helpers; retain process ownership in the launcher.
$env:PSModulePath = [IO.Path]::Combine($PSHOME, 'Modules')
$reviewRoot=[IO.Path]::GetFullPath($RepoRoot)
. (Join-Path $RepoRoot 'tools/ServerStack/EnsureMarketServer.ps1') -RepoRoot $RepoRoot
function Assert-SelectedMarketSync {
    foreach ($pair in @(
        @{path=$script:MarketConfig; relative='externalservices\market-server\config\market-server.local.toml'},
        @{path=$script:MarketDatabase; relative='externalservices\market-server\data\generated\market.sqlite'},
        @{path=$script:MarketTopologySync; relative='server\scripts\syncLivingEconomyMarketTopology.js'}
    )) {
        $expected=[IO.Path]::Combine($reviewRoot,$pair.relative)
        if ([IO.Path]::GetFullPath($pair.path) -ne $expected) { throw 'Unexpected Living Universe Market preparation target.' }
        $entry=$expected
        while ($entry) {
            if ([IO.File]::GetAttributes($entry) -band [IO.FileAttributes]::ReparsePoint) { throw 'Redirected Market preparation path.' }
            $entry=[IO.Path]::GetDirectoryName($entry)
        }
    }
    $sha=[Security.Cryptography.SHA256]::Create()
    try {
        $computed=[BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes($script:MarketConfig))).Replace('-','')
        if ($computed -ne $ExpectedMarketConfig) { throw 'Market configuration changed before synchronization.' }
    } finally { $sha.Dispose() }
}
Assert-SelectedMarketSync
foreach($name in @('Get-MarketSourceDigest','Test-MarketBuildRequired','Write-MarketBuildStamp','Invoke-BatchFile')) {
    Get-Command $name -ErrorAction Stop | Out-Null
}
if (Test-MarketReady) { throw 'A market is already using the local ports. Stop it from its owner before starting this LU installation.' }
$digest=Get-MarketSourceDigest
if (-not (Test-Path -LiteralPath $script:MarketConfig -PathType Leaf)) { throw 'LU market configuration is missing. Run LU setup first.' }
if (-not (Test-Path -LiteralPath $script:MarketDatabase -PathType Leaf) -or
    (Get-Item -LiteralPath $script:MarketDatabase -Force).Length -lt 512) {
    throw 'The LU Market is missing or incomplete. Recover this world before restarting. No seed was requested.'
}
Assert-SelectedMarketSync
& node $script:MarketTopologySync --database $script:MarketDatabase --static-data (Join-Path $reviewRoot '_local/gameStore/data')
if ($LASTEXITCODE -ne 0) { throw 'LU market station topology synchronization failed.' }
# A prior LU CLI build pins the executable hash as well as the sources.
# A batch-only rebuild would leave that receipt pointing at the old binary.
$receipt = Join-Path (Split-Path -Parent $script:MarketExe) 'market-server.lu-build.json'
$useCli = Test-Path -LiteralPath $receipt -PathType Leaf
$rebuild = Test-MarketBuildRequired -SourceDigest $digest
if ($useCli) {
    if ([IO.File]::GetAttributes($receipt) -band [IO.FileAttributes]::ReparsePoint) { throw 'Redirected LU Market receipt.' }
    $verify = "const p=require('./tools/lu-update/marketProgram').checkWriterFenceBaseline(process.cwd()); if(!p.ok || p.how!=='lu-native-receipt') process.exitCode=1"
    & node -e $verify
    if ($LASTEXITCODE -ne 0) { $rebuild = $true }
}
if ($rebuild) {
    Write-Host 'Building the market binary from this LU revision...'
    if ($useCli) {
        # LU's CLI resolves data from --install and rejects inherited overrides.
        $dataRoot = $env:EVEJS_DATA_ROOT
        $repoRootEnv = $env:EVEJS_REPO_ROOT
        try {
            $env:EVEJS_DATA_ROOT = $null
            $env:EVEJS_REPO_ROOT = $null
            & node tools/lu-update.js build-market --install $reviewRoot
            if ($LASTEXITCODE -ne 0) { throw 'LU could not rebuild the verified Market program.' }
        } finally {
            $env:EVEJS_DATA_ROOT = $dataRoot
            $env:EVEJS_REPO_ROOT = $repoRootEnv
        }
        & node -e $verify
        if ($LASTEXITCODE -ne 0) { throw 'LU could not verify the rebuilt Market program.' }
    } else {
        Invoke-BatchFile -Path $script:MarketBuildLauncher -Arguments @('build-release')
    }
    if ((Get-MarketSourceDigest) -ne $digest) { throw 'Market sources changed during the build.' }
    if (-not (Test-Path -LiteralPath $script:MarketExe -PathType Leaf)) { throw 'LU market build did not create its executable.' }
    Write-MarketBuildStamp -SourceDigest $digest
}
Write-Host 'LU market topology and source-matched build are ready. The launcher will start and own the market process.'
exit 0
