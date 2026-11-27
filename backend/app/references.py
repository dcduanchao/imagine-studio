import io
from PIL import Image, ImageOps
MAX_BYTES=10*1024*1024
def normalize(raw):
    if not raw or len(raw)>MAX_BYTES: raise ValueError("Image exceeds 10 MB")
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in ("PNG","JPEG","WEBP") or im.width*im.height>16_000_000:
            raise ValueError("Unsupported image format or dimensions")
        out=io.BytesIO()
        ImageOps.exif_transpose(im).convert("RGB").save(out,format="PNG")
        if out.tell()>MAX_BYTES: raise ValueError("Normalized image exceeds 10 MB")
        return out.getvalue()
