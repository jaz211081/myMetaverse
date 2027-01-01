"""走進一間要多下載多少：這間自己的模型、光影圖、反射圖，加上只有這間用到的貼圖（全屋共用的材質不算）。

全部房間同一種算法：實際傳送的大小（模型經 gzip，貼圖和光影圖本來就壓過，原樣）。
共用材質有兩份名單，兩份算出來都不可超過。上限和原因在 room_limits.json。
超過時先縮沒有字的牆面和布料，或把檔案換回舊的；不要調高上限。
"""
import collections
import gzip
import json
from pathlib import Path

import pytest

from conftest import SITE, tour

HERE = Path(__file__).parent
SHARED = json.loads((HERE / 'shared_materials.json').read_text(encoding='utf-8'))
LIMITS = json.loads((HERE / 'room_limits.json').read_text(encoding='utf-8'))


def limit(room, which):
    if room in LIMITS['rooms']:
        return LIMITS['rooms'][room][which]
    return LIMITS['big' if room in LIMITS['bigRooms'] else 'small' if room in LIMITS['smallRooms'] else 'normal']


def sent(path):
    data = path.read_bytes()
    if path.suffix == '.json':          # Windows 取出檔案時換行會變成 CRLF，線上送出的是 LF
        data = data.replace(b'\r\n', b'\n')
    return len(gzip.compress(data, 6)) if path.suffix in ('.glb', '.json') else len(data)


def weights(shared):
    base = SITE / 'tours' / tour()['id']
    defs = json.loads((base / 'materials/materials.json').read_text(encoding='utf-8'))
    ready = [i for i, s in tour()['spaces'].items() if s.get('status') == 'ready']
    names = {}
    for i in ready:
        lists = json.loads((base / 'spaces' / i / 'space.json').read_text(encoding='utf-8')).get('materials', {})
        names[i] = {m for part in ('shell', 'props') for m in lists.get(part, [])}
    rooms = collections.Counter(m for v in names.values() for m in v)
    size = {}
    for i in ready:
        # 門關著時的光影圖（closed）是另一種狀態，不會和開著的一起載
        total = sum(sent(f) for f in (base / 'spaces' / i).iterdir() if 'closed' not in f.name)
        own = {f for m in names[i] if rooms[m] == 1 and m not in shared
               for f in defs.get(m, {}).values() if isinstance(f, str) and f.endswith('.ktx2')}
        size[i] = (total + sum(sent(base / 'materials' / f) for f in own)) / 1e6
    return size


@pytest.mark.parametrize('which', ['shared', 'house'])
def test_entering_a_room_adds_little(which):
    over = []
    for i, mb in weights(set(SHARED[which])).items():
        top = limit(i, which)
        print(f'{i} {mb:.3f} MB（上限 {top}）')
        if mb > top:
            over.append(f'{i} {mb:.3f} MB，上限 {top}')
    assert not over, '走進這幾間要多下載太多：' + '；'.join(over)
