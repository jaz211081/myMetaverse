"""從烘焙端 roomkit.py 的 SUN 產生網站方向，不匯入房屋資料。"""
import argparse
import ast
import math
from pathlib import Path

OUTPUT = Path(__file__).resolve().parents[2] / 'site/js/viewer/space3d/sun.js'


def direction(source):
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'SUN' for t in node.targets):
            az, el, _, _ = ast.literal_eval(node.value)
            a, e = math.radians(az), math.radians(el)
            # far.py 的 Z 朝上向量，經 export_glb.yup 轉成 (x, z, -y)
            return math.sin(a) * math.cos(e), math.sin(e), -math.cos(a) * math.cos(e)
    raise ValueError('找不到 roomkit.SUN')


def generate(source):
    values = ', '.join(f'{v:.9f}' for v in direction(source))
    return f'// 由 tools/build3d/sky_sun.py 從 roomkit.SUN 產生，請勿手改。\nexport const SUN = [{values}];\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('roomkit', type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    expected = generate(args.roomkit.read_text(encoding='utf-8-sig'))
    if args.check:
        if OUTPUT.read_text(encoding='utf-8') != expected:
            parser.error('太陽方向已變，請重新產生 sun.js')
    else:
        OUTPUT.write_text(expected, encoding='utf-8')
    print(expected.strip())
