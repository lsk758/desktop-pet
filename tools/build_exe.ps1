# 一键打包脚本：在任意目录执行，产物输出到 desktop-pet\dist\小卡尺机器人.exe
# 用法（先激活装有 PySide6 和 pyinstaller 的 Python 环境）：
#   pwsh -File tools\build_exe.ps1
param(
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$work = Join-Path $env:TEMP "kachi_pet_build"
$dist = Join-Path $root "dist"

# 确保图标存在
if (-not (Test-Path (Join-Path $root "assets\icon.ico"))) {
    & $Python (Join-Path $root "tools\make_icon.py")
}

& $Python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name "小卡尺机器人" `
    --icon (Join-Path $root "assets\icon.ico") `
    --add-data "$root\assets\frames;assets\frames" `
    --distpath $dist `
    --workpath (Join-Path $work "work") `
    --specpath $work `
    (Join-Path $root "main.py")

# 已有 config.json（用户自己调过的设置）时不覆盖，首次打包才复制默认配置
if (-not (Test-Path (Join-Path $dist "config.json"))) {
    Copy-Item (Join-Path $root "config.json") (Join-Path $dist "config.json") -Force
}
Copy-Item (Join-Path $root "README.md") (Join-Path $dist "使用说明.md") -Force
Write-Host "打包完成：$(Join-Path $dist '小卡尺机器人.exe')"
