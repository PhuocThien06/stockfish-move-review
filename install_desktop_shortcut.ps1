$project = $PSScriptRoot
$launcher = Join-Path $project 'dist\StockfishReview\StockfishReview.exe'
if (Test-Path (Join-Path $project 'dist-fixed\StockfishReview\StockfishReview.exe')) {
    $launcher = Join-Path $project 'dist-fixed\StockfishReview\StockfishReview.exe'
}
if (Test-Path (Join-Path $project 'dist-current\StockfishReview\StockfishReview.exe')) {
    $launcher = Join-Path $project 'dist-current\StockfishReview\StockfishReview.exe'
}
$script = Join-Path $project 'stockfish_review.py'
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
$shortcut.Description = 'Mở Stockfish Review từ D:\Chess'
$shortcut.Save()
Write-Output $shortcutPath
