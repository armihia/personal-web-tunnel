"""桌面窗口和托盘，仅使用现有本机管理界面。"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

from PySide6.QtCore import QFile, QIODevice, QObject, QTimer, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPen, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QMenu, QMessageBox, QPushButton, QSystemTrayIcon, QVBoxLayout, QWidget


def manager_origin(address: str) -> str:
    parsed = urllib.parse.urlsplit(address)
    if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment
            or parsed.username is not None or parsed.password is not None):
        raise ValueError("桌面管理器需要本机回环管理地址。")
    return f"http://127.0.0.1:{parsed.port}/"


def desktop_name(origin: str) -> str:
    return f"PersonalWebTunnel.Desktop.{urllib.parse.urlsplit(origin).port}"


def show_existing(origin: str) -> bool:
    socket = QLocalSocket()
    socket.connectToServer(desktop_name(origin))
    found = socket.waitForConnected(150)
    if found:
        socket.write(b"show")
        socket.flush()
        socket.disconnectFromServer()
    return found


class BackendCheck(QObject):
    ready = Signal()
    failed = Signal(str)

    def __init__(self, origin: str, root: Path):
        super().__init__()
        self.origin, self.root = origin, root
        self.cancelled = threading.Event()

    def available(self) -> bool:
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(self.origin + "api/status", timeout=2) as response:
                if response.url != self.origin + "api/status":
                    return False
                state = json.loads(response.read(1024 * 1024))
                return isinstance(state, dict) and "mappings" in state and "desired" in state
        except (OSError, ValueError):
            return False

    def start(self):
        threading.Thread(target=self.run, name="desktop-backend-check", daemon=True).start()

    def run(self):
        try:
            if not self.available():
                if self.cancelled.is_set():
                    return
                script = self.root / "start-manager.ps1"
                if not script.is_file():
                    raise RuntimeError("未找到本机后台启动脚本。")
                powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
                # 普通入口会复用已有后台，不传入会重启服务的协作切换参数。
                subprocess.Popen(
                    [str(powershell), "-NoProfile", "-ExecutionPolicy", "Bypass",
                     "-WindowStyle", "Hidden", "-File", str(script)],
                    cwd=self.root, creationflags=subprocess.CREATE_NO_WINDOW,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                deadline = time.monotonic() + 22
                while not self.available():
                    if self.cancelled.wait(0.25):
                        return
                    if time.monotonic() >= deadline:
                        raise RuntimeError("等待本机管理服务超时，请检查后台日志后重试。")
            if not self.cancelled.is_set():
                self.ready.emit()
        except Exception as error:
            if not self.cancelled.is_set():
                self.failed.emit(str(error))


def brand_icon() -> QIcon:
    image = QPixmap(64, 64)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#3267ec"))
    painter.drawRoundedRect(0, 0, 64, 64, 18, 18)
    painter.setPen(QPen(QColor("white"), 5, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawLine(20, 44, 44, 20)
    painter.drawLine(26, 20, 44, 20)
    painter.drawLine(44, 20, 44, 38)
    painter.end()
    return QIcon(image)


class DesktopBridge(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window

    @Slot()
    def openBrowser(self):
        self.window.open_browser()


class ManagerWindow(QMainWindow):
    def __init__(self, origin: str, root: Path):
        super().__init__()
        self.origin, self.root = manager_origin(origin), root.resolve()
        self.exiting = self.notified = self.loaded = False
        self.web = None
        self.checker = None
        self.setWindowTitle("网站穿透")
        self.setWindowIcon(brand_icon())
        self.resize(1100, 760)
        self.setMinimumSize(780, 560)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        self.loading = QWidget()
        self.loading.setStyleSheet("background:#f6f8fb;color:#1d2939;font-family:'Microsoft YaHei UI';")
        layout = QVBoxLayout(self.loading)
        layout.setContentsMargins(60, 70, 60, 40)
        heading = QLabel("网站穿透")
        heading.setStyleSheet("font-size:30px;font-weight:600;")
        self.message = QLabel("正在打开本机管理界面…")
        self.message.setStyleSheet("color:#748094;font-size:14px;")
        self.message.setWordWrap(True)
        self.retry = QPushButton("重试")
        self.retry.setVisible(False)
        self.retry.clicked.connect(self.begin_load)
        web_button = QPushButton("在浏览器打开")
        web_button.clicked.connect(self.open_browser)
        for button in (self.retry, web_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedWidth(150)
            button.setStyleSheet("QPushButton{background:white;border:1px solid #dfe5ee;border-radius:8px;padding:11px;color:#46556c;}QPushButton:hover{border-color:#abc1ef;}")
        layout.addStretch()
        for widget in (heading, self.message, self.retry, web_button):
            layout.addWidget(widget)
        layout.addStretch(2)
        self.setCentralWidget(self.loading)

        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip("网站穿透 · 后台保持运行")
        menu = QMenu(self)
        menu.addAction("打开管理窗口", self.restore_window)
        menu.addAction("在浏览器打开", self.open_browser)
        menu.addSeparator()
        menu.addAction("退出桌面管理器", self.exit_desktop)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.tray_activated)
        self.tray.messageClicked.connect(self.restore_window)
        self.tray.show()

    def begin_load(self):
        if self.checker is not None:
            return
        self.retry.hide()
        self.message.setText("正在打开本机管理界面…")
        self.checker = BackendCheck(self.origin, self.root)
        self.checker.ready.connect(self.load_page)
        self.checker.failed.connect(self.load_failed)
        self.checker.start()

    def load_failed(self, message: str):
        self.checker = None
        self.message.setText(message)
        self.retry.show()

    def load_page(self):
        self.checker = None
        if self.exiting:
            return
        if self.web is not None:
            self.web.load(QUrl(self.origin))
            return
        try:
            from PySide6.QtWebChannel import QWebChannel
            from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineScript
            from PySide6.QtWebEngineWidgets import QWebEngineView

            origin = self.origin
            window = self

            class ManagerPage(QWebEnginePage):
                def acceptNavigationRequest(self, url, kind, is_main_frame):
                    if url.toString() == "about:blank":
                        return True
                    if window.is_manager_page(url):
                        return True
                    if is_main_frame and kind == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
                        window.open_external(url)
                    return False

            # 每次桌面进程使用独立的内存配置，收起窗口不会销毁页面。
            self.profile = QWebEngineProfile(QApplication.instance())
            self.web = QWebEngineView(self)
            self.page = ManagerPage(self.profile, self.web)
            self.web.setPage(self.page)
            self.web.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            self.channel = QWebChannel(self.page)
            self.bridge = DesktopBridge(self)
            self.channel.registerObject("desktop", self.bridge)
            self.page.setWebChannel(self.channel)
            self.page.newWindowRequested.connect(self.new_window)
            resource = QFile(":/qtwebchannel/qwebchannel.js")
            if not resource.open(QIODevice.OpenModeFlag.ReadOnly):
                raise RuntimeError("无法加载桌面窗口组件。")
            channel_source = bytes(resource.readAll()).decode("utf-8")
            resource.close()
            script = QWebEngineScript()
            script.setName("desktop-controls")
            script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
            script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
            script.setRunsOnSubFrames(False)
            script.setSourceCode(
                "(function(){if(location.origin!==" + json.dumps(origin.rstrip("/")) +
                "||location.pathname!=='/')return;\n" + channel_source + "\n"
                "window.__TUNNEL_DESKTOP__=true;"
                "let bridge=null,pending=false;"
                "window.addEventListener('tunnel:open-browser',function(){"
                "if(bridge)bridge.openBrowser();else pending=true;});"
                "new QWebChannel(qt.webChannelTransport,function(channel){"
                "bridge=channel.objects.desktop;if(pending)bridge.openBrowser();});})();"
            )
            self.page.scripts().insert(script)
            self.page.loadFinished.connect(self.page_loaded)
            self.web.load(QUrl(self.origin))
        except Exception as error:
            self.load_failed(str(error))

    def page_loaded(self, success: bool):
        self.loaded = success
        if success:
            if self.centralWidget() is not self.web:
                self.takeCentralWidget()
                self.loading.hide()
                self.setCentralWidget(self.web)
        else:
            self.message.setText("本机管理界面暂时不可用，请稍后重试。")
            self.retry.show()

    def is_manager_page(self, url: QUrl) -> bool:
        expected = QUrl(self.origin)
        return (url.scheme() == expected.scheme() and url.host() == expected.host()
                and url.port() == expected.port() and url.path() in ("", "/")
                and not url.userName() and not url.password())

    def open_external(self, url: QUrl):
        if url.scheme() in ("http", "https") and not url.userName() and not url.password():
            QDesktopServices.openUrl(url)

    def new_window(self, request):
        if request.isUserInitiated():
            self.open_external(request.requestedUrl())

    def open_browser(self):
        self.open_external(QUrl(self.origin))

    def tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore_window()

    def restore_window(self):
        if self.exiting:
            return
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()
        if self.loaded:
            self.page.runJavaScript("window.dispatchEvent(new Event('tunnel:resume'))")

    def closeEvent(self, event):
        if self.exiting:
            self.tray.hide()
            if self.checker is not None:
                self.checker.cancelled.set()
            event.accept()
            return
        event.ignore()
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.hide()
            if not self.notified:
                self.notified = True
                self.tray.showMessage("网站穿透仍在运行", "点击托盘图标可以重新打开管理窗口。",
                                      QSystemTrayIcon.MessageIcon.Information, 2000)
        else:
            self.showMinimized()

    def exit_desktop(self):
        self.exiting = True
        self.close()


def main():
    parser = argparse.ArgumentParser(description="网站穿透桌面管理器")
    parser.add_argument("--origin", required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    origin = manager_origin(args.origin)
    app = QApplication([sys.argv[0]])
    app.setApplicationName("网站穿透")
    app.setQuitOnLastWindowClosed(False)
    if show_existing(origin):
        return 0
    from PySide6.QtCore import QSharedMemory
    # 本机命名管道在 Windows 上允许多个监听者，额外使用系统锁保证只有一个窗口。
    lock = QSharedMemory(desktop_name(origin) + ".lock")
    if not lock.create(1):
        if lock.error() != QSharedMemory.SharedMemoryError.AlreadyExists:
            QMessageBox.warning(None, "网站穿透", "无法创建桌面窗口锁。" + lock.errorString())
            return 1
        for _ in range(12):
            if show_existing(origin):
                return 0
            time.sleep(0.05)
        QMessageBox.warning(None, "网站穿透", "管理窗口正在启动，请稍后再试。")
        return 1
    window = ManagerWindow(origin, args.root)
    server = QLocalServer(app)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not server.listen(desktop_name(origin)):
        QMessageBox.warning(None, "网站穿透", "无法打开桌面管理窗口的本机入口。")
        return 1

    def restore():
        while server.hasPendingConnections():
            connection = server.nextPendingConnection()
            connection.close()
            connection.deleteLater()
        window.restore_window()

    server.newConnection.connect(restore)
    window.destroyed.connect(app.quit)
    window.show()
    QTimer.singleShot(0, window.begin_load)
    result = app.exec()
    server.close()
    lock.detach()
    return result


if __name__ == "__main__":
    raise SystemExit(main())
