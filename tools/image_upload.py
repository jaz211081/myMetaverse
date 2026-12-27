"""編輯模式的圖片上傳：檢查、轉成網頁用 WebP、安全地寫進 site/tours/<tour-id>/images/。

由 tools/serve.py --edit 使用。伺服器自己解碼並重新編碼，所以不管瀏覽器送來什麼，
寫進專案的一定是新畫出來的 WebP：方向已轉正，沒有 EXIF／GPS／XMP／ICC。
"""
import io
import os
import re
import secrets
import threading
import time
import warnings
from pathlib import Path

MAX_BYTES = 40 * 1024 * 1024       # 上傳檔案上限
MAX_PIXELS = 110_000_000           # 解碼後像素上限（1 億畫素手機照片放得下；擋掉解壓縮炸彈）
MAX_SIDE = 2048                    # 輸出長邊
TARGET_BYTES = 1024 * 1024         # 輸出盡量不超過 1MB
FORMATS = ('JPEG', 'PNG', 'WEBP')

TOUR_ID = re.compile(r'[a-z0-9][a-z0-9_-]*')
RESERVED = re.compile(r'(con|prn|aux|nul|com\d|lpt\d)')   # Windows 保留名稱

try:
    from PIL import Image, ImageCms, ImageOps, features
    # has_transparency_data 是 Pillow 10.1 才有的
    READY = features.check('webp') and hasattr(Image.Image, 'has_transparency_data')
except ImportError:
    READY = False

_lock = threading.Lock()           # 一次只解一張，大圖才不會同時吃光記憶體


class UploadError(Exception):
    """status：HTTP 狀態碼；訊息直接顯示在編輯頁，用白話。"""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def images_dir(site: Path, tour_id: str, known_ids) -> Path:
    """回傳導覽的圖片資料夾。只接受導覽清單裡有的 id，而且實際位置必須就在 site/tours/<id>/images。"""
    if not TOUR_ID.fullmatch(tour_id) or RESERVED.fullmatch(tour_id) or tour_id not in known_ids:
        raise UploadError(400, '找不到這個導覽')
    tour_dir = site.resolve() / 'tours' / tour_id
    target = tour_dir / 'images'
    if not (tour_dir / 'tour.json').is_file() or target.resolve() != target:   # 捷徑／連結會指到別處
        raise UploadError(400, '找不到這個導覽')
    return target


def to_webp(data: bytes) -> bytes:
    """解碼 → 縮小 → 轉正 → 重新編碼。不是圖片或太大就丟 UploadError。"""
    too_big = UploadError(413, f'圖片的像素太多（上限約 {MAX_PIXELS // 1_000_000} 百萬像素），請先縮小再上傳')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', Image.DecompressionBombWarning)   # 像素上限自己檢查
            im = Image.open(io.BytesIO(data), formats=FORMATS)
        if im.width * im.height > MAX_PIXELS:
            raise too_big
        orientation = _orientation(im)
        profile = im.info.get('icc_profile')
        if im.format == 'JPEG':
            im.draft(None, (MAX_SIDE, MAX_SIDE))      # 大照片直接解成較小的尺寸，省記憶體
        im.load()                                     # 真的解碼：截斷或壞掉的檔案在這裡失敗
        if im.mode.startswith('I;16'):
            im = im.point(lambda v: v / 256).convert('L')
        im = _to_srgb(im, profile)
        im.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        clean = Image.new(im.mode, im.size)           # 全新的圖，只搬像素，不帶任何中繼資料
        clean.paste(im)
        clean.getexif()[0x0112] = orientation
        clean = ImageOps.exif_transpose(clean)
        clean.info.clear()
        return _encode(clean)
    except UploadError:
        raise
    except Image.DecompressionBombError:
        raise too_big from None
    except MemoryError:
        raise too_big from None
    except Exception:                                 # Pillow 對壞檔會丟各種例外，一律當成不是圖片
        raise UploadError(415, '這個檔案不是可以讀取的 JPG、PNG 或 WebP 圖片（可能壞掉了，或只是改了副檔名）') from None


def _orientation(im) -> int:
    try:
        return im.getexif().get(0x0112, 1)
    except Exception:                                 # EXIF 壞掉的照片仍可以用，只是沒有方向資訊
        return 1


def _to_srgb(im, profile):
    mode = 'RGBA' if im.has_transparency_data else 'RGB'
    if profile and im.mode in ('RGB', 'RGBA', 'CMYK'):
        try:
            out = 'RGBA' if im.mode == 'RGBA' else 'RGB'
            im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                                           ImageCms.createProfile('sRGB'), outputMode=out)
        except Exception:                             # 色彩描述檔壞掉就照原本的顏色
            pass
    return im.convert(mode)


def _encode(im) -> bytes:
    while True:
        for quality in (82, 72, 60):
            out = io.BytesIO()
            im.save(out, 'WEBP', quality=quality, method=4, exif=b'', icc_profile=b'', xmp=b'')
            if out.tell() <= TARGET_BYTES:
                return out.getvalue()
        if max(im.size) <= 1024:
            return out.getvalue()
        im = im.resize((max(1, im.width * 3 // 4), max(1, im.height * 3 // 4)), Image.Resampling.LANCZOS)


def write_new(folder: Path, data: bytes) -> str:
    """寫成新檔並回傳圖片 id。先寫暫存檔、寫完才改名，中斷不會留下看似完成的壞檔；絕不覆蓋既有檔。"""
    folder.mkdir(exist_ok=True)
    tmp = folder / f'.{secrets.token_hex(8)}.part'
    try:
        with open(tmp, 'xb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        for _ in range(20):
            image_id = new_id()
            final = folder / f'{image_id}.webp'
            try:
                if os.name == 'nt':
                    os.rename(tmp, final)             # Windows：目標已存在會失敗
                else:
                    os.link(tmp, final)               # 其他系統的 rename 會覆蓋，改用硬連結
                return image_id
            except FileExistsError:
                continue
        raise UploadError(500, '產生檔名失敗，請再試一次')
    finally:
        tmp.unlink(missing_ok=True)


def new_id() -> str:
    # 不用原檔名：可能有中文、空白或人名
    return f'img_{time.strftime("%Y%m%d-%H%M%S")}_{secrets.token_hex(3)}'


def save_upload(site: Path, tour_id: str, known_ids, data: bytes) -> str:
    folder = images_dir(site, tour_id, known_ids)
    with _lock:
        return write_new(folder, to_webp(data))
