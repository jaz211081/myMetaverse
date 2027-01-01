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


def closed_light(base, room):
    """這間的關門光影檔名，和影響它的門（空間 id/door_名稱）。"""
    meta = json.loads((base / 'spaces' / room / 'space.json').read_text(encoding='utf-8'))
    return set((meta.get('lightmaps') or {}).get('closed', [])), meta.get('door')


def starts_closed(base, door):
    """這扇門平常是不是關著：自動門，或模型裡寫明一開始關著（規則同 doors.js 的 doorOf）。"""
    space, name = door.split('/')
    if name in tour()['spaces'][space].get('autoDoors', {}):
        return True
    data = (base / 'spaces' / space / 'props.glb').read_bytes()
    nodes = json.loads(data[20:20 + int.from_bytes(data[12:16], 'little')])['nodes']
    leaves = [n.get('extras', {}) for n in nodes if n.get('name', '').rsplit('_', 1)[0] == name]
    assert leaves, f'{space} 的模型裡沒有 {name}'
    return any(e.get('slide_start') == 'closed' or ('turn_at' in e and not e.get('turn_closed') and e.get('turn_open')) for e in leaves)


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
        # 關門那份光影：平常開著的門，拉上才下載，另外算（test_door_light.py）；平常就關著的門，一進來就會下載，算進來
        closed, door = closed_light(base, i)
        later = closed if door and not starts_closed(base, door) else set()
        total = sum(sent(f) for f in (base / 'spaces' / i).iterdir() if f.name not in later)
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
