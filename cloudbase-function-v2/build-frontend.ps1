$ErrorActionPreference = 'Stop'

$repositoryRoot = Split-Path -Parent $PSScriptRoot
$frontendRoot = Join-Path $repositoryRoot 'vue-checkin'
$frontendDist = Join-Path $frontendRoot 'dist'
$publicRoot = Join-Path $PSScriptRoot 'public'
$previousApiBaseUrl = $env:VITE_API_BASE_URL

try {
    $env:VITE_API_BASE_URL = ''
    npm --prefix $frontendRoot run build
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}
finally {
    if ($null -eq $previousApiBaseUrl) {
        Remove-Item Env:VITE_API_BASE_URL -ErrorAction SilentlyContinue
    }
    else {
        $env:VITE_API_BASE_URL = $previousApiBaseUrl
    }
}

New-Item -ItemType Directory -Force -Path $publicRoot | Out-Null
Copy-Item -Path (Join-Path $frontendDist '*') -Destination $publicRoot -Recurse -Force
