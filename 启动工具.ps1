# PDF 选区裁剪合并工具 — Windows PowerShell 启动入口
# 兼容 Windows PowerShell 5.1 与 PowerShell 7+（pwsh）
#
# 用法（任选其一）：
#   powershell -ExecutionPolicy Bypass -File ".\启动工具.ps1"
#   pwsh -File ".\启动工具.ps1"
# 双击运行需先把 .ps1 关联到 PowerShell（或右键选择「使用 PowerShell 运行」）。

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if (-not $root) {
    $root = Split-Path -Parent $MyInvocation.MyCommand.Path
}
$target = Join-Path $root '启动工具.pyw'
$venv = Join-Path $root '.venv\Scripts\pythonw.exe'

function Show-LaunchError([string]$message) {
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show($message, 'PDF 选区裁剪合并工具', 'OK', 'Error') | Out-Null
}

try {
    if (Test-Path -LiteralPath $venv) {
        $exe = $venv
    } elseif (Get-Command pythonw.exe -ErrorAction SilentlyContinue) {
        $exe = (Get-Command pythonw.exe).Source
    } elseif (Get-Command python.exe -ErrorAction SilentlyContinue) {
        $exe = (Get-Command python.exe).Source
    } else {
        throw '未找到 Python。请安装 Python 3.14，然后在项目目录执行：python -m venv .venv 与 .venv\Scripts\pip install -e .'
    }
    Start-Process -FilePath $exe -ArgumentList ('"' + $target + '"') `
        -WorkingDirectory $root -WindowStyle Hidden
} catch {
    Show-LaunchError ('启动失败：' + $_.Exception.Message)
}
