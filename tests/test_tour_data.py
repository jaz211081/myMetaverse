"""導覽資料驗證：直接在瀏覽器裡跑 site/js/core/validate.js（驗證邏輯只有那一份）。"""
import hashlib
import json
import subprocess
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / 'site'
TOURS = [t['id'] for t in json.loads((SITE / 'tours' / 'index.json').read_text(encoding='utf-8'))['tours']]

VALIDATE = """async (tourId) => {
  const v = await import('/js/core/validate.js');
  const t = await (await fetch(`/tours/${tourId}/tour.json`)).json();
  const r = v.validateTour(t);
  return { errors: r.errors.concat(await v.checkAssets(t, (u, o) => fetch('/' + u, o))), warnings: r.warnings };
}"""


@pytest.mark.parametrize('tour_id', TOURS)
def test_tour_is_valid(page, base_url, tour_id):
    page.goto(base_url + 'tours/index.json')  # 同源頁面即可 import 模組，不必載入整個場景
    result = page.evaluate(VALIDATE, tour_id)
    for w in result['warnings']:
        warnings.warn(w)  # 警告不讓測試失敗，但會列在 pytest 摘要裡
    assert result['errors'] == []


@pytest.mark.parametrize('tour_id', TOURS)
def test_tour_json_is_canonical(page, base_url, tour_id):
    """tour.json 必須是 serializeTour() 的輸出格式，編輯器存檔時才不會產生無關的 diff。"""
    page.goto(base_url + 'tours/index.json')
    text = (SITE / 'tours' / tour_id / 'tour.json').read_text(encoding='utf-8').replace('\r\n', '\n')
    canonical = page.evaluate("""async (text) => {
      const m = await import('/js/core/tour.js');
      return m.serializeTour(JSON.parse(text));
    }""", text)
    assert text == canonical


@pytest.mark.parametrize('tour_id', TOURS)
def test_every_node_walkable(tour_id):
    """只走門：從起點到得了每個 node，每個 node 也都走得回起點。"""
    tour = json.loads((SITE / 'tours' / tour_id / 'tour.json').read_text(encoding='utf-8'))
    out = {k: [e['to'] for e in n.get('exits', [])] for k, n in tour['nodes'].items()}
    back = {k: [a for a in out if k in out[a]] for k in out}
    for name, graph in (('從起點走不到', out), ('走不回起點', back)):
        seen, queue = {tour['start']}, [tour['start']]
        while queue:
            for to in graph[queue.pop()]:
                if to not in seen:
                    seen.add(to)
                    queue.append(to)
        assert set(out) - seen == set(), name


@pytest.mark.parametrize('tour_id', TOURS)
def test_pano_files_tracked(tour_id):
    """全景圖只提交 tour.json 有用到的（網站公開，不留多餘照片）。

    產生出來還沒選用的全景圖留在本機、不加入 git；選用後 commit 時要連同圖檔一起加。
    兩種不一致都只列警告：使用者可能正在編輯模式裡換圖。
    """
    try:
        out = subprocess.run(['git', 'ls-files', '--', f'site/tours/{tour_id}/pano/'],
                             cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip('沒有 git')
    tracked = {Path(f).name.split('@')[0] for f in out.splitlines() if f.endswith('.webp')}
    tour = json.loads((SITE / 'tours' / tour_id / 'tour.json').read_text(encoding='utf-8'))
    used = {n['pano'] for n in tour['nodes'].values()}
    missing = sorted(used - tracked)
    if missing:
        warnings.warn(f'{tour_id}：tour.json 用到但還沒加入 git 的全景圖（commit 時要一起加）：{"、".join(missing)}')
    unused = sorted(tracked - used)
    if unused:
        warnings.warn(f'{tour_id}：已加入 git 但 tour.json 沒用到的全景圖 {len(unused)} 張（空間調整完要刪掉）')


@pytest.mark.parametrize('tour_id', TOURS)
def test_info_images_tracked(tour_id):
    """資訊點圖片：用到但還沒加入 git、或沒有資訊點用到的，都列警告（編輯頁移除圖片時不刪檔案）。"""
    folder = f'site/tours/{tour_id}/images/'
    try:
        out = subprocess.run(['git', 'ls-files', '--', folder], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip('沒有 git')
    tracked = {Path(f).stem for f in out.splitlines() if f.endswith('.webp')}
    on_disk = {p.stem for p in (ROOT / folder).glob('*.webp')}
    tour = json.loads((SITE / 'tours' / tour_id / 'tour.json').read_text(encoding='utf-8'))
    used = {i['image'] for n in tour['nodes'].values() for i in n.get('infos', []) if i.get('image')}
    if used - tracked:
        warnings.warn(f'{tour_id}：tour.json 用到但還沒加入 git 的資訊點圖片（commit 時要一起加）：{"、".join(sorted(used - tracked))}')
    unused = sorted((tracked | on_disk) - used)
    if unused:
        warnings.warn(f'{tour_id}：沒有資訊點用到的圖片 {len(unused)} 張（確定不用再刪掉，不要一起 commit）：{"、".join(unused)}')


VALIDATE_INFO = """async (info) => {
  const v = await import('/js/core/validate.js'), m = await import('/js/core/tour.js');
  const t = { schemaVersion: 1, id: 't', title: 't', start: 'a', floors: [{ id: '1f', label: '1F' }],
    nodes: { a: { label: 'a', floor: '1f', pano: 'p', infos: [{ type: 'text', yaw: 0, ...info }] } } };
  const asked = [];
  const missing = await v.checkAssets(t, async u => { asked.push(u); return { ok: !u.includes('/images/') }; });
  return { errors: v.validateTour(t).errors, missing, back: JSON.parse(m.serializeTour(t)).nodes.a.infos[0] };
}"""


def test_info_image_validation(page, base_url):
    page.goto(base_url + 'tours/index.json')
    for info in ({'text': '字'}, {'text': '字', 'image': 'img_1'}, {'image': 'img_1'}):
        r = page.evaluate(VALIDATE_INFO, info)
        assert r['errors'] == []
        assert r['back'] == {'type': 'text', 'yaw': 0, **info}
        assert len(r['missing']) == (1 if 'image' in info else 0)      # 檔案不存在會被 checkAssets 抓到
    for bad in ('', '../x', '..\\x', 'a/b', 'C:x', 'x.webp', '%2e%2e', 'A', None, 5):
        assert page.evaluate(VALIDATE_INFO, {'text': '字', 'image': bad})['errors'], bad
    assert page.evaluate(VALIDATE_INFO, {})['errors']


VALIDATE_SPACE = """async ([space, node]) => {
  const v = await import('/js/core/validate.js'), m = await import('/js/core/tour.js');
  const t = { schemaVersion: 1, id: 't', title: 't', start: 'a', floors: [{ id: '1f', label: '1F' }],
    nodes: { a: { label: 'a', floor: '1f', pano: 'p', ...node } }, spaces: { s: { status: 'draft', floor: '1f', ...space } } };
  const asked = [];
  await v.checkAssets(t, async u => { asked.push(u); return { ok: true }; });
  const back = m.serializeTour(t);
  return { errors: v.validateTour(t).errors, asked: asked.filter(u => u.includes('/spaces/')).sort(),
    keys: Object.keys(JSON.parse(back)), same: m.serializeTour(JSON.parse(back)) === back };
}"""


def test_hides_reach_neighbors_of_neighbors(page, base_url):
    """hides：樓梯上會同時載著上下兩層，隔壁的隔壁也能列；再遠的不行。"""
    page.goto(base_url + 'tours/index.json')
    errors = page.evaluate("""async () => {
      const { validateTour } = await import('/js/core/validate.js'), s = (neighbors, more) => ({ status: 'draft', floor: '1f', neighbors, ...more });
      const run = far => validateTour({ schemaVersion: 1, id: 't', title: 't', start: 'n', floors: [{ id: '1f', label: '1F' }], nodes: { n: { label: 'n', floor: '1f', pano: 'p' } },
        spaces: { a: s(['b'], { hides: { [far]: { parts: ['x'], area: [0, 0, 1, 1] } } }), b: s(['a', 'c']), c: s(['b', 'd']), d: s(['c']) } }).errors.filter(e => e.includes('hides'));
      return ['b', 'c', 'd'].map(k => run(k).length);
    }""")
    assert errors == [0, 0, 1]


def test_sees_reach_neighbors_of_neighbors(page, base_url):
    """sees：穿過隔壁看得到的隔壁的隔壁也能列（廁所門外先是餐廳、再過去是走道）；再遠的、自己、不存在的不行。"""
    page.goto(base_url + 'tours/index.json')
    errors = page.evaluate("""async () => {
      const { validateTour } = await import('/js/core/validate.js'), s = (neighbors, more) => ({ status: 'draft', floor: '1f', neighbors, ...more });
      const run = seen => validateTour({ schemaVersion: 1, id: 't', title: 't', start: 'n', floors: [{ id: '1f', label: '1F' }], nodes: { n: { label: 'n', floor: '1f', pano: 'p' } },
        spaces: { a: s(['b'], { sees: [seen] }), b: s(['a', 'c']), c: s(['b', 'd']), d: s(['c']) } }).errors.filter(e => e.includes('.sees'));
      return ['b', 'c', 'd', 'a', 'x'].map(k => run(k).length);
    }""")
    assert errors == [0, 0, 1, 1, 1]


def test_no_duplicate_textures():
    """3D 共用材質裡，同一種用途（底色、法線、粗糙度、縮小版）的貼圖內容不可重複：同一張圖只下載一次。用 materials.json 都指到同一個檔來修。"""
    for folder in SITE.glob('tours/*/materials'):
        maps = json.loads((folder / 'materials.json').read_text(encoding='utf-8'))
        same = {}
        for m in maps.values():
            for use in ('basecolor', 'normal', 'arm', 'small'):
                if m.get(use):
                    same.setdefault((use, hashlib.sha256((folder / m[use]).read_bytes()).hexdigest()), set()).add(m[use])
        again = [sorted(v) for v in same.values() if len(v) > 1]
        assert not again, f'{folder.parent.name}：內容相同的貼圖 {again}'


def test_space_validation(page, base_url):
    page.goto(base_url + 'tours/index.json')
    good = {'space': 's', 'eye': [0, 1.55, 0], 'panoYaw': 12.5}
    r = page.evaluate(VALIDATE_SPACE, [{}, good])
    assert r['errors'] == [] and r['same']
    assert r['asked'] == ['tours/t/spaces/s/col.glb', 'tours/t/spaces/s/shell.glb']
    assert r['keys'].index('spaces') < r['keys'].index('nodes')
    r = page.evaluate(VALIDATE_SPACE, [{'generator': 'test-a'}, good])
    assert r['errors'] == [] and r['asked'] == []
    hides = lambda space, parts, area: {'neighbors': ['s'], 'hides': {space: {'parts': parts, 'area': area}}}
    assert page.evaluate(VALIDATE_SPACE, [hides('s', ['x'], [0, -2, 1, 1]), good])['errors'] == []
    many = lambda *rules: {'neighbors': ['s'], 'hides': {'s': [{'parts': p, 'area': a} for p, a in rules]}}
    assert page.evaluate(VALIDATE_SPACE, [many((['x'], [0, -2, 1, 1]), (['y'], [0, -2, 1, 0])), good])['errors'] == []
    assert len(page.evaluate(VALIDATE_SPACE, [many((['x'], [0, -2, 1, 1]), (['y'], [1, 0, 0, 1])), good])['errors']) == 1
    assert page.evaluate(VALIDATE_SPACE, [{'fixed': True, 'outsideLight': 0.4, 'bodyRadius': 0.13, 'slim': {'area': [0, 0, 1, 1], 'radius': 0.15}}, good])['errors'] == []
    assert page.evaluate(VALIDATE_SPACE, [{'outsideLight': 4.5}, good])['errors'] == []
    for space, node in [
        ({'status': 'done'}, good), ({'floor': '9f'}, good), ({'neighbors': ['nope']}, good), ({'sees': ['nope']}, good), ({'far': 'far-street'}, good), ({'simple': ['nope']}, good), ({'simple': ['s']}, good), ({'simple': 's'}, good), ({'simpleNear': {'s': [0, 0, 0]}}, good), ({'simpleNear': []}, good), ({'curtains': {}}, good), ({'curtains': [{'parts': [], 'at': [0, 0, 0], 'min': [0, 0, 0], 'max': [1, 1, 1]}]}, good), ({'curtains': [{'parts': ['p'], 'at': [0, 0], 'min': [0, 0, 0], 'max': [1, 1, 1]}]}, good),
        ({'curtains': [{'parts': ['p'], 'at': [0, 0, 0], 'min': [0, 2, 0], 'max': [1, 1, 1]}]}, good),
        (hides('nope', ['x'], [0, 0, 1, 1]), good), (hides('s', [], [0, 0, 1, 1]), good), (hides('s', 'x', [0, 0, 1, 1]), good), (hides('s', ['x'], [1, 0, 0, 1]), good), (hides('s', ['x'], [0, 0, 1]), good), ({'far': ['street']}, good),
        ({'fixed': 'yes'}, good), ({'bodyRadius': 0.1}, good), ({'bodyRadius': 0.3}, good), ({'bodyRadius': '0.13'}, good), ({'slim': {'area': [0, 0, 1, 1], 'radius': 0.1}}, good), ({'slim': {'area': [1, 0, 0, 1], 'radius': 0.15}}, good), ({'slim': {'radius': 0.15}}, good), ({'outsideLight': 0}, good), ({'outsideLight': -1}, good), ({'outsideLight': '0.5'}, good),
        ({'viewLight': {'s': 1}}, good), ({'viewLight': {'missing': 4.5}}, good), ({'viewLight': []}, good), ({'skyFrom': 's'}, good), ({'viewFade': .1}, good), ({'viewLight': {'s': [1, 1, 1]}}, good),
        ({'generator': 'test-a', 'status': 'ready'}, good),
        ({'baked': 'yes'}, good), ({'baked': True, 'generator': 'test-a'}, good),
        ({}, {'space': 's'}), ({}, {'eye': [0, 1, 0]}), ({}, {**good, 'space': 'x'}), ({}, {**good, 'eye': [0, 1]}),
        ({}, {**good, 'panoYaw': '1'}), ({}, {**good, 'infos': [{'type': 'text', 'text': '字', 'yaw': 0, 'at': [1, 2]}]}),
    ]:
        assert page.evaluate(VALIDATE_SPACE, [space, node])['errors'], (space, node)


GOOD_META = {'range': 8, 'lightmaps': {'open': ['lm_open@low.ktx2', 'lm_open@1k.ktx2'], 'closed': ['lm_closed@1k.ktx2']},
             'door': 'demo-b/door_x', 'mirror': 'M_a', 'lights': [[1, 2, 1]], 'probes': [{'file': 'p.ktx2', 'center': [1, 1, 1], 'min': [0, 0, 0], 'max': [2, 2, 2]}]}


def test_baked_space_files(page, base_url):
    """烘好的空間：space.json 與 materials.json 列出的檔案都要存在，內容要合理。"""
    page.goto(base_url + 'tours/index.json')
    check = """async meta => {
      const v = await import('/js/core/validate.js');
      const t = { id: 't', nodes: {}, spaces: { s: { status: 'draft', floor: '1f', baked: true } } };
      const files = { 'materials/materials.json': { M_a: { basecolor: 'gone.ktx2' } }, 'spaces/s/space.json': meta };
      return v.checkAssets(t, async url => {
        const f = files[url.replace('tours/t/', '')];
        return f ? new Response(JSON.stringify(f)) : new Response('', { status: /gone/.test(url) ? 404 : 200 });
      });
    }"""
    assert page.evaluate(check, GOOD_META) == ['materials.M_a：找不到檔案 tours/t/materials/gone.ktx2']
    bad = [{'range': 0}, {'door': None}, {'mirror': 'M_none'}, {'door': 'door_x'}, {'backdrop': 'x.glb'}, {'lights': [[1, 2]]}, {'lights': [[1, 2, 1]] * 5}, {'lightmaps': {'open': []}},
           {'probes': GOOD_META['probes'] * 3}, {'probes': [{**GOOD_META['probes'][0], 'center': [9, 1, 1]}]}]
    for change in bad:
        meta = {k: v for k, v in {**GOOD_META, **change}.items() if v is not None}
        assert any('space.json' in m for m in page.evaluate(check, meta)), change


# 遠景和別間的簡化版：一個檔最多 15,000 個三角形、只畫 1 次。例外寫明檔名和數字，要加新的先問過
FAR_LIMIT = (15000, 1)
FAR_EXCEPTIONS = {
    'far-street.glb': (22000, 4),        # 對街：樓房、街道、樹葉（照貼圖去背）、柏油各畫一次；三角形目前 21,993。2026-12-31 驗收同意，只限這個檔
    'far-outside-rear.glb': (15000, 2),  # 屋後：本體和青色網（照貼圖去背）各畫一次；三角形目前 4,333。2027-01-01 已同意，只限這個檔
}


def test_far_files_stay_light():
    for path in sorted((SITE / 'tours').glob('*/far/*.glb')):
        data = path.read_bytes()
        doc = json.loads(data[20:20 + int.from_bytes(data[12:16], 'little')])
        parts = [p for n in doc['nodes'] if 'mesh' in n for p in doc['meshes'][n['mesh']]['primitives']]
        triangles = sum(doc['accessors'][p['indices']]['count'] // 3 for p in parts)
        most, draws = FAR_EXCEPTIONS.get(path.name, FAR_LIMIT)
        assert triangles <= most and len(parts) <= draws, f'{path.name}：{triangles} 個三角形、畫 {len(parts)} 次，上限 {most}、{draws}'


ATLASES = Path(__file__).with_name('atlas_versions.json')     # 裝新檔時一起更新，見檔案裡的 note


def glb_materials(path):
    data = path.read_bytes()
    return json.loads(data[20:20 + int.from_bytes(data[12:16], 'little')]).get('materials', [])


def test_atlas_matches_model():
    """圖集（M_keep_*：一張圖放很多東西，每樣東西各取一塊）要和模型同一版。
    2026-12-31：一樓廁所的模型照新圖集排好，材質卻還標著借用舊的那張，門上的字和花磚都貼錯。"""
    sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    known = json.loads(ATLASES.read_text(encoding='utf-8'))['rooms']
    problems = []
    for folder in sorted((SITE / 'tours').glob('*/spaces/*')):
        materials = folder.parents[1] / 'materials'
        defs, meta = json.loads((materials / 'materials.json').read_text(encoding='utf-8')), json.loads((folder / 'space.json').read_text(encoding='utf-8'))
        now = {}
        for part in ('shell', 'props'):
            path = folder / f'{part}.glb'
            if not path.is_file():
                continue
            used = set()
            for m in glb_materials(path):
                name, base = m['name'], (m.get('extras') or {}).get('texture') or m['name']
                used.add(base)
                if name.startswith('M_keep_') and base != name and (defs.get(name) or {}).get('basecolor'):
                    problems.append(f'{folder.name}/{part}：{name} 有自己的圖集，卻貼成 {base}')
            # space.json 的清單決定先抓哪些貼圖、要多早抓：有貼圖的都要列到，不能多也不能少
            listed = {b for b in used if (defs.get(b) or {}).get('basecolor')} ^ {m for m in meta['materials'][part] if (defs.get(m) or {}).get('basecolor')}
            if listed:
                problems.append(f'{folder.name}/space.json 的 {part} 材質清單和模型不同：{sorted(listed)}')
            files = sorted(defs[b]['basecolor'] for b in used if b.startswith('M_keep_') and b in defs)
            if files:
                now[f'{part}.glb'] = sha(path)
                now.update({f: sha(materials / f) for f in files})
        if now != known.get(f'{folder.parents[1].name}/{folder.name}', {}):
            problems.append(f'{folder.name}：模型或圖集換過，要確認兩者同一版，再更新 {ATLASES.name}')
    assert not problems, '\n'.join(problems)


OUTSIDE_TAGS = Path(__file__).with_name('outside_tags.json')     # 哪些材質一定要有標記，見檔案裡的 note


def outside_tag_problems(tours):
    """清單列的材質都要在、標記都要對；模型裡有標記的也都要列進清單，之後不見才查得到。"""
    listed, problems = json.loads(OUTSIDE_TAGS.read_text(encoding='utf-8'))['tags'], []
    for path in sorted(tours.glob('*/spaces/*/*.glb')):
        key = f'{path.parents[2].name}/{path.parent.name}/{path.name}'
        found = {m.get('name'): m.get('extras') or {} for m in glb_materials(path)}
        want = listed.get(key, {})
        for name, space in want.items():
            if name not in found:
                problems.append(f'{key}：找不到材質 {name}，改名或換掉的話要更新 {OUTSIDE_TAGS.name}')
                continue
            for tag in ('probe', 'lightAs'):
                if found[name].get(tag) != space:
                    problems.append(f'{key}：{name} 的 {tag} 應該是 {space}，現在是 {found[name].get(tag) or "沒有"}')
        problems += [f'{key}：{name} 有朝外標記，沒列進 {OUTSIDE_TAGS.name}' for name, e in found.items() if name not in want and ('probe' in e or 'lightAs' in e)]
    problems += [f'{key}：清單有列，檔案不見了' for key in listed if not (tours / key.replace('/', '/spaces/', 1)).is_file()]
    return problems


def test_outside_materials_keep_tags():
    """2026-12-31：一樓大廳和玄關重新匯出後少了標記，大門從外面看幾乎全黑。"""
    problems = outside_tag_problems(SITE / 'tours')
    assert not problems, '\n'.join(problems)
