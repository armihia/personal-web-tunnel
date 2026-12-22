[CmdletBinding()]
param([string]$PythonExe)
$ErrorActionPreference='Stop'
try {
    . (Join-Path $PSScriptRoot 'common\Tunnel.Common.ps1')
    Assert-TunnelWindows
    $settings=Get-TunnelSettings
    $port=17890
    if ($settings.PSObject.Properties['ManagerPort']) { $port=[int]$settings.ManagerPort }

    # 已有窗口直接唤回，跳过 Python 和页面的初始化。
    $pipe=New-Object IO.Pipes.NamedPipeClientStream('.', "PersonalWebTunnel.Desktop.$port", [IO.Pipes.PipeDirection]::Out)
    try {
        $pipe.Connect(150)
        exit 0
    } catch [TimeoutException] {
    } catch [IO.IOException] {
    } finally { $pipe.Dispose() }

    $candidates=@()
    if ($PythonExe) {
        if (-not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) { throw '指定的 Python 可执行文件不存在。' }
        $candidates+=@((Resolve-Path -LiteralPath $PythonExe).Path)
    } else {
        if ($env:CONDA_PREFIX) { $candidates+=@(Join-Path $env:CONDA_PREFIX 'python.exe') }
    }
    $command=Get-Command python.exe -ErrorAction SilentlyContinue
    if ($command -and $command.Source) { $candidates+=@($command.Source) }
    $candidates+=@(Join-Path $PSScriptRoot 'client\python\python.exe')
    $guiPython=$null
    $probe=@'
import sys
try:
    from PySide6 import QtWidgets, QtWebEngineWidgets, QtWebChannel
except Exception:
    sys.exit(1)
'@
    foreach ($candidate in ($candidates | Select-Object -Unique)) {
        if (-not (Test-Path -LiteralPath $candidate)) { continue }
        & $candidate -c $probe
        if ($LASTEXITCODE -eq 0) { $guiPython=$candidate; break }
        if ($PythonExe) { break }
    }
    if (-not $guiPython) {
        throw '未找到带 PySide6 的 Python。请先按 desktop\README.md 安装桌面依赖，或使用“启动管理器.cmd”打开网页管理。'
    }
    $pythonw=Join-Path (Split-Path -Parent $guiPython) 'pythonw.exe'
    if (Test-Path -LiteralPath $pythonw) { $guiPython=$pythonw }
    $script=Join-Path $PSScriptRoot 'desktop\main.py'
    $arguments='-X utf8 "'+$script+'" --origin "http://127.0.0.1:'+$port+'/" --root "'+$PSScriptRoot+'"'
    Start-Process -FilePath $guiPython -ArgumentList $arguments -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
} catch {
    Write-Error $_ -ErrorAction Continue
    Add-Type -AssemblyName System.Windows.Forms
    [Windows.Forms.MessageBox]::Show($_.Exception.Message,'网站穿透桌面管理器') | Out-Null
    exit 1
}
