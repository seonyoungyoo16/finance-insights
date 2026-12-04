$ErrorActionPreference = 'Stop'
$configPath = Join-Path $PSScriptRoot 'local-only\pc-connection.json'
if (-not (Test-Path -LiteralPath $configPath)) { throw '이 PC의 비공개 연결 설정을 먼저 구성해 주세요.' }
$pcConfig = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
$qaPath = Join-Path $PSScriptRoot 'qa'
New-Item -ItemType Directory -Path $qaPath -Force | Out-Null
$listening = Get-NetTCPConnection -LocalPort 8783 -State Listen -ErrorAction SilentlyContinue
if (-not $listening) {
    $arguments = @('-m', 'backend.pc_bridge', '--data', ('"' + $pcConfig.dataDir + '"'), '--token-file', ('"' + $pcConfig.tokenFile + '"'))
    Start-Process -FilePath $pcConfig.python -ArgumentList $arguments -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $qaPath 'pc-bridge.stdout.log') -RedirectStandardError (Join-Path $qaPath 'pc-bridge.stderr.log')
}
if ($pcConfig.ticktickExe -and (Test-Path -LiteralPath $pcConfig.ticktickExe)) {
    Start-Process -FilePath $pcConfig.ticktickExe -WindowStyle Hidden
}
