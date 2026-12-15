$project = $PSScriptRoot
$releaseMarker = Join-Path $project 'current_release.txt'
if (-not (Test-Path -LiteralPath $releaseMarker)) {
    throw "Chưa có bản EXE đã kiểm tra: $releaseMarker"
}
$launcher = Join-Path $project (Get-Content -LiteralPath $releaseMarker -TotalCount 1)
$icon = Join-Path $project 'assets\stockfish_review.ico'

foreach ($path in @($launcher, $icon)) {
    if (-not (Test-Path -LiteralPath $path)) {
        throw "Không tìm thấy: $path"
    }
}

$desktop = [Environment]::GetFolderPath('Desktop')
$shortcutPath = Join-Path $desktop 'Stockfish Review.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $launcher
$shortcut.Arguments = ''
$shortcut.WorkingDirectory = $project
$shortcut.IconLocation = $icon + ',0'
$shortcut.Description = 'Mở Stockfish Review'
$shortcut.Save()
Write-Output $shortcutPath
