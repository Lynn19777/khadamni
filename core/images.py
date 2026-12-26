"""Uploaded pictures.

Every picture is re-encoded once, on upload: the EXIF rotation is applied, the EXIF data
(camera, GPS position) is dropped, and the longest side is capped. A phone photo of 4 MB
becomes about 300 KB, and a file that is not really a picture is refused.

Listing photos also get a small copy for the cards, stored next to the photo with a
".thumb.jpg" ending, so the data model does not change.
"""
from io import BytesIO
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils.translation import gettext as _
from PIL import Image, ImageOps

MAX_SIDE = 1600           # the listing gallery on a high-density screen
THUMB_SIDE = 640          # cards and thumbnails: about 320 CSS pixels wide, at 2x
MAX_PIXELS = 60_000_000   # 60 megapixels: more than any phone camera, still safe to decode


def _open(f, side):
    im = Image.open(f)
    if im.width * im.height > MAX_PIXELS:
        raise ValidationError(_("“%(name)s” is too large: pictures can have at most 60 megapixels.")
                              % {"name": Path(getattr(f, "name", "")).name})
    if im.format == "JPEG":
        # decode a JPEG at 1/2, 1/4 or 1/8 scale when the result stays at least as big as needed:
        # several times faster, and far less memory
        scale = min(side / im.width, side / im.height, 1)
        im.draft(im.mode, (max(1, int(im.width * scale)), max(1, int(im.height * scale))))
    im = ImageOps.exif_transpose(im)     # also loads the picture: a broken file fails here
    im.thumbnail((side, side), Image.LANCZOS)
    return im


def _has_alpha(im):
    return im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)


def _jpeg(im, quality):
    if _has_alpha(im):  # flatten transparency on white
        bg = Image.new("RGB", im.size, "white")
        bg.paste(im.convert("RGBA"), mask=im.convert("RGBA").getchannel("A"))
        im = bg
    buf = BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
    return buf.getvalue()


def shrink_upload(f, side=MAX_SIDE):
    """Return the uploaded picture re-encoded (JPEG, or PNG when it has transparency)."""
    name = Path(f.name).stem[:60] or "picture"
    try:
        im = _open(f, side)
    except ValidationError:
        raise
    except Exception:  # not a picture, truncated, or a format Pillow can't read
        raise ValidationError(_("“%(name)s” is not a picture that can be opened.") % {"name": Path(f.name).name})
    if _has_alpha(im):
        buf = BytesIO()
        im.save(buf, "PNG")
        return ContentFile(buf.getvalue(), name=name + ".png")
    return ContentFile(_jpeg(im, 82), name=name + ".jpg")


def thumb_name(name):
    p = Path(name)
    return str(p.with_name(p.stem + ".thumb.jpg"))


def make_thumb(name, side=THUMB_SIDE):
    """Write the small copy of a stored picture (replacing an older one)."""
    with default_storage.open(name, "rb") as f:
        data = _jpeg(_open(f, side), 78)
    target = thumb_name(name)
    if default_storage.exists(target):
        default_storage.delete(target)
    default_storage.save(target, ContentFile(data))


def thumb_url(name):
    """URL of the small copy, or of the picture itself when there is none (older pictures)."""
    t = thumb_name(name)
    return default_storage.url(t if default_storage.exists(t) else name)
