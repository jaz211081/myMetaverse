"""從原圖產生網頁用全景圖：<pano-id>@2k.webp、<pano-id>@4k.webp（見 AGENTS.md「圖片與隱私」）。

用法：
    python tools/build_panos.py raw/v2 tpe-old-home --prefix v2_ --only-missing
    python tools/build_panos.py raw/legacy-2024 tpe-old-home --prefix v1_ --id-from name --only-missing

- pano id = 前綴 + 原圖檔名的一部分：
    --id-from number（預設）：最後一段數字，給相機原始檔名（IMG_20250114_100028_00_071 → v2_071）
    --id-from name：整個檔名，轉小寫（1f_01-1 → v1_1f_01-1）
- pano id 發佈後不改名，所以同一批照片之後也要用同樣的參數。
- 輸出到 site/tours/<tour-id>/pano/；不寫入 EXIF/GPS 等中繼資料。
- 原圖必須是 2:1 equirectangular。
"""
import argparse
import re
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SIZES = {'2k': 2048, '4k': 4096}
EXTS = {'.webp', '.jpg', '.jpeg', '.png', '.tif', '.tiff'}
Image.MAX_IMAGE_PIXELS = 200_000_000  # 360 相機原圖可達 7000 萬像素以上


def pano_id(path: Path, prefix: str, mode: str):
    """回傳 pano id；取不到時回傳 None。"""
    if mode == 'name':
        return prefix + re.sub(r'[^a-z0-9_-]+', '_', path.stem.lower())
    m = re.search(r'(\d+)$', path.stem)
    return prefix + m.group(1) if m else None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('src', type=Path, help='原圖資料夾')
    ap.add_argument('tour', help='導覽 id（site/tours/ 底下的資料夾名）')
    ap.add_argument('--prefix', default='', help='pano id 前綴，例如 v2_')
    ap.add_argument('--id-from', choices=['number', 'name'], default='number',
                    help='pano id 取自檔名最後一段數字（number，預設）或整個檔名（name）')
    ap.add_argument('--sizes', default='2k,4k', help='要產生的尺寸，逗號分隔（2k、4k）')
    ap.add_argument('--quality', type=int, default=80, help='WebP 品質（預設 80）')
    ap.add_argument('--only-missing', action='store_true', help='已存在的輸出檔就跳過')
    args = ap.parse_args()

    sizes = [s.strip() for s in args.sizes.split(',') if s.strip()]
    for s in sizes:
        if s not in SIZES:
            sys.exit(f'未知尺寸：{s}（可用：{", ".join(SIZES)}）')

    out_dir = ROOT / 'site' / 'tours' / args.tour / 'pano'
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in args.src.iterdir() if p.suffix.lower() in EXTS)
    if not files:
        sys.exit(f'{args.src} 裡沒有圖片')

    seen = {}
    for src in files:
        pid = pano_id(src, args.prefix, args.id_from)
        if pid is None:
            print(f'⚠ {src.name} 檔名結尾沒有數字，跳過（整個檔名當 id 請加 --id-from name）')
            continue
        if pid in seen:
            sys.exit(f'pano id 重複：{pid}（{seen[pid].name} 與 {src.name}）')
        seen[pid] = src
        todo = [s for s in sizes if not (args.only_missing and (out_dir / f'{pid}@{s}.webp').exists())]
        if not todo:
            continue
        with Image.open(src) as im:
            w, h = im.size
            if abs(w - 2 * h) > 2:
                print(f'⚠ {src.name} 不是 2:1（{w}x{h}），跳過')
                continue
            im = im.convert('RGB')
            for s in todo:
                tw = SIZES[s]
                out = out_dir / f'{pid}@{s}.webp'
                im.resize((tw, tw // 2), Image.LANCZOS).save(out, 'WEBP', quality=args.quality, method=6)
                print(f'{src.name} → {out.relative_to(ROOT)} ({out.stat().st_size // 1024} KB)')


if __name__ == '__main__':
    main()
