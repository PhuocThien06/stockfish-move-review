$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
$python = Join-Path $project '.venv\Scripts\python.exe'
$buildId = Get-Date -Format 'yyyyMMdd-HHmmss'
$relativeExe = "release-builds\$buildId\StockfishReview\StockfishReview.exe"
$exe = Join-Path $project $relativeExe
$dist = Join-Path $project "release-builds\$buildId"
$work = Join-Path $project "work\build-$buildId"

if (-not (Test-Path -LiteralPath $python)) {
    throw "Không tìm thấy môi trường Python: $python"
}

Push-Location $project
try {
    & $python -m PyInstaller --clean --noconfirm --workpath $work --distpath $dist StockfishReview.spec
    if ($LASTEXITCODE -ne 0) { throw 'Đóng gói EXE thất bại.' }

    $smoke = Start-Process -FilePath $exe -ArgumentList '--self-test' -PassThru -Wait -WindowStyle Hidden
    if ($smoke.ExitCode -ne 0) { throw "EXE self-test thất bại: $($smoke.ExitCode)" }

    # The previous release remains available if the build or smoke test fails.
    Set-Content -LiteralPath (Join-Path $project 'current_release.txt') -Value $relativeExe -Encoding ascii
    & (Join-Path $project 'install_desktop_shortcut.ps1')
    Write-Output "Bản mới: $exe"
} finally {
    Pop-Location
}
