import unittest
import httpx
from app.diagnostics import error_code
class DiagnosticsTests(unittest.TestCase):
    def test_http(self):
        for status,code in [(401,"provider_auth"),(429,"provider_quota"),(500,"provider_http_error")]:
            req=httpx.Request("GET","https://example.com")
            self.assertEqual(error_code(httpx.HTTPStatusError("secret",request=req,response=httpx.Response(status))),code)
    def test_timeout(self):self.assertEqual(error_code(httpx.ReadTimeout("secret")),"provider_timeout")
