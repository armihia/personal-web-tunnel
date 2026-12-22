# 桌面管理器 / Desktop manager

双击项目根目录的 `启动桌面管理器.cmd` 或 `启用协作模式.cmd`。桌面和网页使用同一套界面及本机管理接口。

关闭窗口会收起到系统托盘，点击图标或再次启动可以恢复原窗口和未保存的表单。“退出桌面管理器”只关闭桌面窗口。停止穿透使用界面的“停止隧道”或项目原有停止脚本。

网页管理继续使用 `启动管理器.cmd`，也可以从桌面窗口或托盘菜单选择“在浏览器打开”。重新打开窗口会读取状态，不会重新发布映射；“刷新映射”仍执行手动重新应用。

## 安装依赖

在准备使用的 Python 环境里安装 PySide6。

```powershell
conda install -c conda-forge pyside6
```

也可以使用该环境的 pip。

```powershell
python -m pip install -r desktop/requirements.txt
```

启动入口默认检查已激活的 conda 环境、PATH 中的 `python.exe` 和可选的 `client/python/python.exe`，选择已安装 PySide6 的环境。也可明确指定解释器，此时仅使用指定的环境。

```powershell
.\start-desktop.ps1 -PythonExe 'C:\Path\To\Python\python.exe'
```

桌面仅连接 `127.0.0.1` 上的管理服务，复用正在运行的后台。后台未启动时调用项目原有的普通启动入口，不自动切换或重启服务。

## English

Install PySide6 in your Python environment with conda or the pip command above. Double-click `启动桌面管理器.cmd` or `启用协作模式.cmd`. Use `start-desktop.ps1 -PythonExe` to select an interpreter explicitly.

Closing the window keeps it in the system tray. Click the tray icon or launch the manager again to restore the same page and any unsaved form. “Exit desktop manager” closes the window; use the tunnel's stop button or the existing stop script to stop publishing.

The desktop and browser share the same HTML, CSS and loopback API. Browser mode remains available through `启动管理器.cmd`. Restoring the desktop reads status without reloading the page or republishing mappings. An existing backend is reused; the normal backend launcher is called only when the backend is unavailable.

PySide6 and Qt are third-party dependencies installed separately. See the [Qt for Python installation guide](https://doc.qt.io/qtforpython-6/gettingstarted.html) and [licence information](https://doc.qt.io/qtforpython-6/licenses.html).
