"""隔离测试桌面和真实网页，不连接生产后台。"""
import copy
import http.server
import importlib.util
import json
import os
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QCoreApplication, QEvent, QUrl
    from PySide6.QtNetwork import QLocalServer
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon
except ImportError as error:
    raise unittest.SkipTest("桌面测试需要安装 desktop/requirements.txt 中的可选依赖") from error

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tunnel_desktop", ROOT / "desktop/main.py")
desktop = importlib.util.module_from_spec(spec)
spec.loader.exec_module(desktop)


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, value):
        self.send_body(status, json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json")

    def send_body(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.server.calls.append(("GET", self.path, None))
        if self.path == "/api/session":
            self.reply(200, {"token": "desktop-test-session"})
        elif self.path == "/api/status":
            with self.server.guard:
                self.server.inflight += 1
                self.server.max_inflight = max(self.server.max_inflight, self.server.inflight)
            try:
                time.sleep(self.server.status_delay)
                state = copy.deepcopy(self.server.state)
                state["mappings"][0]["lease_revision"] = time.monotonic()
                self.reply(200, state)
            finally:
                with self.server.guard:
                    self.server.inflight -= 1
        elif self.path in ("/", "/style.css", "/app.js"):
            asset = ROOT / "manager/web" / ({"/": "index.html"}.get(self.path, self.path[1:]))
            content_type = {".html": "text/html", ".js": "application/javascript", ".css": "text/css"}[asset.suffix]
            self.send_body(200, asset.read_bytes(), content_type)
        else:
            self.reply(404, {"error": "测试接口不存在"})

    def do_POST(self):
        value = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
        self.server.calls.append(("POST", self.path, value))
        origin = f"http://127.0.0.1:{self.server.server_port}"
        if self.headers.get("Origin") != origin or self.headers.get("X-Manager-Token") != "desktop-test-session":
            self.reply(403, {"error": "管理会话无效"})
        elif self.path == "/api/mappings":
            time.sleep(0.1)
            item = dict(value, id="added", local_up=True, published=True,
                        url=f"https://{value['hostname']}/")
            self.server.state["mappings"].append(item)
            self.reply(201, {"ok": True})
        else:
            self.reply(400, {"error": "界面测试禁止控制服务"})


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def wait_for(self, condition, message, seconds=18):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.app.processEvents()
            if condition():
                return
            time.sleep(0.01)
        self.fail(message)

    def evaluate(self, expression):
        result = []
        self.window.page.runJavaScript("JSON.stringify(" + expression + ")", result.append)
        self.wait_for(lambda: bool(result), "页面脚本没有完成")
        return json.loads(result[0]) if result[0] else None

    def execute(self, body):
        return self.evaluate("(()=>{" + body + ";return true;})()")

    def setUp(self):
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.assertNotEqual(self.server.server_port, 17890)
        self.server.calls = []
        self.server.guard = threading.Lock()
        self.server.inflight = self.server.max_inflight = 0
        self.server.status_delay = 0
        self.server.state = {
            "domain": "demo.example.com", "domain_suffix": "example.com", "server": "example.com:7000",
            "connected": True, "desired": True, "distributed": True, "local_only": False,
            "subdomain_supported": True, "automatic_subdomains_supported": True, "error": "",
            "mappings": [{"id": "root", "name": "测试网站", "port": 3000, "path": "/",
                          "enabled": True, "local_up": True, "published": True,
                          "url": "https://demo.example.com/"}],
        }
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.origin = f"http://127.0.0.1:{self.server.server_port}/"
        self.window = desktop.ManagerWindow(self.origin, ROOT)
        self.window.show()
        self.window.begin_load()
        self.wait_for(lambda: self.window.loaded, "桌面页面未加载：" + self.window.message.text())
        self.wait_for(lambda: self.evaluate("document.getElementById('rows').children.length") == 1, "映射未加载")
        self.navigations = []
        self.window.page.loadStarted.connect(lambda: self.navigations.append(True))

    def tearDown(self):
        self.window.exit_desktop()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()
        self.server.shutdown()
        self.server.server_close()

    def test_tray_keeps_page_and_draft_without_republishing(self):
        self.assertEqual(self.evaluate("document.getElementById('exit').textContent"), "在浏览器打开")
        self.execute("document.getElementById('add').click();document.getElementById('name').value='未保存的项目'")
        self.assertEqual(self.evaluate("document.getElementById('path').value"), "")
        self.assertEqual(self.evaluate("document.getElementById('path').placeholder"), "例如/xxx")
        with patch.object(QSystemTrayIcon, "isSystemTrayAvailable", return_value=True):
            self.window.close()
        self.assertFalse(self.window.isVisible())
        self.assertTrue(self.window.tray.isVisible())
        started = time.perf_counter()
        self.window.restore_window()
        restored_ms = (time.perf_counter() - started) * 1000
        self.app.processEvents()
        self.assertTrue(self.window.isVisible())
        self.assertTrue(self.evaluate("document.getElementById('editor').open"))
        self.assertEqual(self.evaluate("document.getElementById('name').value"), "未保存的项目")
        self.assertEqual(self.navigations, [])
        self.assertFalse(any(method != "GET" for method, *_ in self.server.calls))
        self.assertTrue(self.server.state["connected"])
        print(f"托盘恢复耗时 {restored_ms:.1f} ms；保留页面和表单；没有重新发布")

    def test_rows_keep_identity_and_polling_is_serial(self):
        self.execute("window.originalRow=document.getElementById('rows').firstElementChild")
        self.server.status_delay = 0.12
        self.execute("for(let i=0;i<8;i++)refresh(true)")
        self.wait_for(lambda: self.evaluate("updating===null"), "状态请求未结束")
        self.assertTrue(self.evaluate("window.originalRow===document.getElementById('rows').firstElementChild"))
        self.assertEqual(self.server.max_inflight, 1)
        self.execute("document.getElementById('add').click()")
        self.server.state["mappings"][0]["name"] = "状态已更新"
        self.execute("refresh(true)")
        self.wait_for(lambda: self.evaluate("document.querySelector('.site-name').textContent") == "状态已更新", "列表没有更新")
        self.assertTrue(self.evaluate("document.getElementById('editor').open"))

    def test_prefix_save_is_once_and_keeps_https_edit_settings(self):
        self.execute("""
            document.getElementById('add').click();
            document.getElementById('name').value='独立域名测试';
            document.getElementById('port').value='8765';
            document.getElementById('hostname').value='xxx';
            document.getElementById('hostname').dispatchEvent(new Event('input'));
        """)
        self.assertEqual(self.evaluate("document.getElementById('url-preview').textContent"), "https://xxx.example.com/")
        self.assertTrue(self.evaluate("document.getElementById('path').disabled"))
        self.execute("document.getElementById('mapping-form').requestSubmit();document.getElementById('mapping-form').requestSubmit()")
        self.wait_for(lambda: self.evaluate("document.getElementById('rows').children.length") == 2, "映射未保存")
        changes = [(method, path, value) for method, path, value in self.server.calls if method != "GET"]
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0][:2], ("POST", "/api/mappings"))
        self.assertEqual(changes[0][2]["hostname"], "xxx.example.com")
        self.assertEqual(changes[0][2]["path"], "/")
        self.assertEqual(changes[0][2]["port"], 8765)
        self.execute("""edit({id:'root',name:'旧网站',port:3000,path:'/',hostname:'review.example.com',
                          scheme:'https',tls_ca_file:'C:/test-root.pem',enabled:true,strip_prefix:true})""")
        self.assertEqual(self.evaluate("document.getElementById('hostname').value"), "review")
        self.assertEqual(self.evaluate("document.getElementById('ca-file').value"), "C:/test-root.pem")
        self.assertFalse(self.evaluate("document.getElementById('ca-file-label').hidden"))

    def test_existing_window_signal(self):
        server = QLocalServer()
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not server.listen(desktop.desktop_name(self.origin)):
            if "拒绝访问" in server.errorString() or "Access is denied" in server.errorString():
                self.skipTest("当前测试沙箱拒绝创建带用户 ACL 的本机命名管道")
            self.fail(server.errorString())
        received = []
        server.newConnection.connect(lambda: received.append(True))
        try:
            self.assertTrue(desktop.show_existing(self.origin))
            self.wait_for(lambda: bool(received), "已有窗口没有收到打开请求")
        finally:
            server.close()

    def test_navigation_boundary(self):
        self.assertTrue(self.window.is_manager_page(QUrl(self.origin)))
        self.assertFalse(self.window.is_manager_page(QUrl("https://example.com/")))
        self.assertFalse(self.window.is_manager_page(QUrl(self.origin + "api/status")))
        self.assertFalse(self.window.is_manager_page(QUrl(self.origin.replace("127.0.0.1", "localhost"))))
        with self.assertRaises(ValueError):
            desktop.manager_origin("http://example.com/")


if __name__ == "__main__":
    unittest.main(verbosity=2)
