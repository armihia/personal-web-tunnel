"""验证协作连接回退和证书校验的既有行为，不连接公网。"""
from pathlib import Path
import ssl
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from manager.collaboration import (
    CollaborationClient, RegistryTransportUnavailable, RegistryUnavailable,
    loopback_proxy, proxy_https,
)


class TransportTests(unittest.TestCase):
    def client(self):
        direct, proxy = Mock(name="direct"), Mock(name="proxy")
        client = CollaborationClient(
            {"PublicDomain": "demo.example.com", "DirectServerIP": "203.0.113.10"},
            Path("unused-test-token"), connection_factory=direct,
        )
        client.proxy_factory = proxy
        return client, direct, proxy

    def test_only_loopback_http_proxies_are_accepted(self):
        with patch("manager.collaboration.getproxies", return_value={}):
            self.assertEqual(loopback_proxy("http://127.0.0.1:7890"), ("127.0.0.1", 7890))
            self.assertEqual(loopback_proxy("localhost:7890"), ("localhost", 7890))
            self.assertEqual(loopback_proxy("http://[::1]:7890"), ("::1", 7890))
            for value in ("http://example.com:7890", "https://127.0.0.1:7890",
                          "http://user:pass@127.0.0.1:7890", "http://127.0.0.1:7890/path",
                          "http://127.0.0.1:7890?query=1", "http://127.0.0.1:invalid"):
                with self.subTest(value=value):
                    self.assertIsNone(loopback_proxy(value))

    def test_transport_failure_switches_path_and_remembers_success(self):
        client, direct, proxy = self.client()
        payload = {"id": "sample-mapping"}
        with patch.object(client, "_request", side_effect=[
            RegistryTransportUnavailable("连接不可达"), {"ok": True}, {"ok": True}
        ]) as request:
            self.assertEqual(client.request("lease/heartbeat", payload), {"ok": True})
            self.assertTrue(client.prefer_proxy)
            client.request("health")
        self.assertEqual(request.call_args_list[0].args, ("lease/heartbeat", payload, direct))
        self.assertEqual(request.call_args_list[1].args, ("lease/heartbeat", payload, proxy))
        self.assertEqual(request.call_args_list[2].args, ("health", None, proxy))

    def test_failed_proxy_can_return_to_direct_connection(self):
        client, direct, proxy = self.client()
        client.prefer_proxy = True
        with patch.object(client, "_request", side_effect=[
            RegistryTransportUnavailable("代理不可达"), {"ok": True}
        ]) as request:
            client.request("health")
        self.assertFalse(client.prefer_proxy)
        self.assertIs(request.call_args_list[0].args[2], proxy)
        self.assertIs(request.call_args_list[1].args[2], direct)

    def test_certificate_or_service_failure_does_not_change_transport(self):
        for message in ("HTTPS 证书验证失败", "服务身份认证失败"):
            client, direct, _proxy = self.client()
            with self.subTest(message=message), patch.object(
                client, "_request", side_effect=RegistryUnavailable(message)
            ) as request:
                with self.assertRaises(RegistryUnavailable):
                    client.request("health")
                request.assert_called_once_with("health", None, direct)
                self.assertFalse(client.prefer_proxy)

    def test_exchange_distinguishes_certificate_failure_from_connection_failure(self):
        client, _direct, _proxy = self.client()
        for error, transport_error in (
            (ssl.SSLCertVerificationError("测试证书错误"), False),
            (OSError("测试网络中断"), True),
        ):
            connection = Mock()
            connection.request.side_effect = error
            factory = Mock(return_value=connection)
            with self.subTest(transport_error=transport_error), self.assertRaises(RegistryUnavailable) as caught:
                client._exchange("GET", "health", None, {}, factory)
            self.assertEqual(isinstance(caught.exception, RegistryTransportUnavailable), transport_error)
            connection.close.assert_called_once()

    def test_proxy_connection_retains_server_hostname_and_certificate_validation(self):
        connection = proxy_https("demo.example.com", "203.0.113.10", 3, proxy=("127.0.0.1", 7890))
        try:
            self.assertEqual(connection._tunnel_host, "demo.example.com")
            self.assertEqual(connection._tunnel_port, 443)
            self.assertTrue(connection._context.check_hostname)
            self.assertEqual(connection._context.verify_mode, ssl.CERT_REQUIRED)
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main()
