$ErrorActionPreference = "Stop"

# 仅维护者重新构建前端时需要 Node/pnpm 依赖；普通运行不需要 Node。
$root = Split-Path -Parent $PSScriptRoot
$web = Join-Path $root "apps\web"
$static = Join-Path $root "services\api\app\static"

$previousBase = $env:NEXT_PUBLIC_API_BASE_URL
Push-Location $web
try {
    $env:NEXT_PUBLIC_API_BASE_URL = ""
    & ".\node_modules\.bin\next.cmd" build
    if ($LASTEXITCODE -ne 0) { throw "next build failed" }
} finally {
    $env:NEXT_PUBLIC_API_BASE_URL = $previousBase
    Pop-Location
}

if (Test-Path -LiteralPath $static) {
    Remove-Item -Recurse -Force -LiteralPath $static
}
New-Item -ItemType Directory -Force -Path $static | Out-Null
Copy-Item -Recurse -Force -Path (Join-Path $web "out\*") -Destination $static
Write-Host "静态前端已构建并复制到 $static"