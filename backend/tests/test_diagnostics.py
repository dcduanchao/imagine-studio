import unittest
import httpx
from app.diagnostics import error_code
class DiagnosticsTests(unittest.TestCase):
    def test_http(self):
        for status,code in [(401,"provider_auth"),(429,"provider_quota"),(500,"provider_http_error")]:
            req=httpx.Request("GET","https://example.com")
            self.assertEqual(error_code(httpx.HTTPStatusError("secret",request=req,response=httpx.Response(status))),code)
    def test_timeout(self):self.assertEqual(error_code(httpx.ReadTimeout("secret")),"provider_timeout")
    def test_safe_diagnostic(self):
        from app.diagnostics import diagnostic
        req=httpx.Request("POST","https://example.com/?secret=token")
        resp=httpx.Response(429,json={"error":{"code":"insufficient_quota","message":"hf_SECRET"}})
        result=diagnostic(httpx.HTTPStatusError("secret",request=req,response=resp),"upstream_generate")
        self.assertEqual(result["upstream_status"],429)
        self.assertEqual(result["upstream_code"],"insufficient_quota")
        self.assertNotIn("hf_SECRET",str(result))
        self.assertNotIn("https://",str(result))
    def test_dns(self):
        import socket
        self.assertEqual(error_code(socket.gaierror(-2,"private hostname")),"provider_dns")
