import io, unittest
from PIL import Image
from app.references import normalize
class ReferenceTests(unittest.TestCase):
    def test_jpeg(self):
        src=io.BytesIO()
        Image.new("RGB",(20,20)).save(src,format="JPEG")
        self.assertEqual(Image.open(io.BytesIO(normalize(src.getvalue()))).format,"PNG")
    def test_invalid(self):
        with self.assertRaises(OSError):normalize(b"invalid")
    def test_empty(self):
        with self.assertRaises(ValueError):normalize(b"")
