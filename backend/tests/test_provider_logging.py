import unittest
import httpx
from app.provider_logging import preview, response_preview, endpoint, request
class ProviderLoggingTests(unittest.TestCase):
    def test_redaction(self):
        value=preview({"prompt":"test hf_abcdefgh123","api_key":"SECRET","b64_json":"abc","url":"https://host/?signature=123","extra_body":{"token":"abc"}}, "SECRET")
        for secret in ("hf_abcdefgh123","SECRET","signature=123"):
            self.assertNotIn(secret,value)
        self.assertIn("test",value)
    def test_limits(self):
        self.assertLessEqual(len(preview({"prompt":"x "*10000})),2000)
        resp=httpx.Response(200,json={"data":[{"b64_json":"a"*300000}]})
        self.assertIn("body omitted",response_preview(resp))
    def test_html(self):
        resp=httpx.Response(503,text="<html>Service unavailable</html>",headers={"content-type":"text/html"})
        self.assertIn("Service unavailable",response_preview(resp))
    def test_url(self):
        self.assertEqual(endpoint("https://host/v1/models?token=abc"),"https://host/v1/models")
    def test_request(self):
        with httpx.Client(base_url="https://example.com/v1/",headers={"Authorization":"Bearer my-secret"},transport=httpx.MockTransport(lambda r:httpx.Response(503,json={"error":{"message":"my-secret"}}))) as client:
            with self.assertLogs("imagine.provider",level="WARNING") as logs:
                response=request(client,"GET","models")
            self.assertEqual(response.status_code,503)
            self.assertIn("status=503",str(logs.output))
            self.assertNotIn("my-secret",str(logs.output))
