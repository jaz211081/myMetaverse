"""材質貼圖的檢查：小圖（隔壁先用的低解析底色）要和大圖是同一張；公開的檔案裡不放沒人用的貼圖。"""
import json
import re
import struct
from pathlib import Path

import pytest

SITE = Path(__file__).resolve().parent.parent / 'site'
TOURS = [p.parent.parent for p in SITE.glob('tours/*/materials/materials.json')]
KINDS = ('basecolor', 'normal', 'arm', 'small')
# 兩張都縮到長邊 64 格再比（0～255，透明的先乘上不透明度）。mean：平均差；cell：差最多的 1% 格子
MAX_MEAN, MAX_CELL = 4, 24

COMPARE = """async ([base, pairs]) => {
  await new Promise((ok, no) => { const s = document.createElement('script'); s.src = '/vendor/three-0.184.0/addons/libs/basis/basis_transcoder.js'; s.onload = ok; s.onerror = no; document.head.append(s); });
  const M = await BASIS({ locateFile: f => '/vendor/three-0.184.0/addons/libs/basis/' + f }); M.initializeBasis();
  // 透明的先乘上不透明度，再把每一格平均
  const grid = async (name, W, H) => {
    const f = new M.KTX2File(new Uint8Array(await (await fetch(base + name)).arrayBuffer()));
    try {
      if (!f.isValid() || !f.startTranscoding()) throw new Error(name + ' 解不開');
      const w = f.getWidth(), h = f.getHeight();
      if (!W) { const k = 64 / Math.max(w, h); W = Math.max(1, Math.round(w * k)); H = Math.max(1, Math.round(h * k)); }
      const px = new Uint8Array(f.getImageTranscodedSizeInBytes(0, 0, 0, 13));
      if (!f.transcodeImage(px, 0, 0, 0, 13, 0, -1, -1)) throw new Error(name + ' 轉不出來');
      const sum = new Float64Array(W * H * 4), n = new Float64Array(W * H);
      for (let y = 0, i = 0; y < h; y++) for (let x = 0; x < w; x++, i += 4) {
        const c = Math.floor(y * H / h) * W + Math.floor(x * W / w), a = px[i + 3] / 255;
        for (let k = 0; k < 3; k++) sum[c * 4 + k] += px[i + k] * a;
        sum[c * 4 + 3] += px[i + 3]; n[c]++;
      }
      return { W, H, v: sum.map((s, i) => s / (n[i >> 2] || 1)) };
    } finally { f.close(); f.delete(); }
  };
  const out = {};
  for (const [big, small] of pairs) {
    const a = await grid(big), b = await grid(small, a.W, a.H), d = [];
    for (let i = 0; i < a.v.length; i += 4) d.push(Math.max(...[0, 1, 2, 3].map(k => Math.abs(a.v[i + k] - b.v[i + k]))));
    d.sort((x, y) => x - y);
    out[big + ' ' + small] = [d.reduce((x, y) => x + y, 0) / d.length, d[Math.floor(d.length * .99)]];
  }
  return out;
}"""


def materials(tour):
    return json.loads((tour / 'materials/materials.json').read_text(encoding='utf-8'))


def glb_materials(path):
    data = path.read_bytes()
    size = struct.unpack_from('<I', data, 12)[0]
    for m in json.loads(data[20:20 + size]).get('materials', []):
        yield m.get('name')
        yield (m.get('extras') or {}).get('texture')


def texture_problems(files, defs, used, text):
    """沒人用的：materials.json 登記了但沒有模型或程式用到的材質；資料夾裡沒有材質指到的檔案。"""
    named = set(re.findall(r'\bM_[A-Za-z0-9_]+', text))
    idle = sorted(m for m in defs if m not in used and m not in named)
    wanted = {v[k] for m, v in defs.items() if m not in idle for k in KINDS if v.get(k)}
    return idle, sorted(f for f in files if f not in wanted and f not in text)


@pytest.mark.parametrize('tour', TOURS, ids=lambda p: p.name)
def test_small_textures_match_the_large_ones(page, base_url, tour):
    pairs = sorted({(v['basecolor'], v['small']) for v in materials(tour).values() if v.get('small') and v.get('basecolor')})
    page.goto(f'{base_url}tours/index.json')
    diff = page.evaluate(COMPARE, [f'/tours/{tour.name}/materials/', [list(p) for p in pairs]])
    assert len(diff) == len(pairs)
    print(f'比了 {len(pairs)} 組，平均差最大 {max(a for a, _ in diff.values()):.2f}，單格差最大 {max(b for _, b in diff.values()):.1f}')
    wrong = {k: v for k, v in diff.items() if v[0] > MAX_MEAN or v[1] > MAX_CELL}
    assert not wrong, '小圖和大圖不是同一張，要從大圖重做：\n' + '\n'.join(f'{k}：平均差 {a:.1f}、單格差 {b:.0f}' for k, (a, b) in sorted(wrong.items(), key=lambda x: -x[1][0]))


@pytest.mark.parametrize('tour', TOURS, ids=lambda p: p.name)
def test_no_unused_textures(tour):
    used = {m for f in tour.rglob('*.glb') for m in glb_materials(f)}
    text = '\n'.join(f.read_text(encoding='utf-8') for f in [*SITE.glob('js/**/*.js'), tour / 'tour.json', *tour.glob('spaces/*/*.json')])
    idle, files = texture_problems([f.name for f in (tour / 'materials').glob('*.ktx2')], materials(tour), used, text)
    assert not idle and not files, f'沒人用的材質 {len(idle)} 個：{idle}\n沒人用的貼圖 {len(files)} 個：{files}'


def test_unused_check_catches_leftovers():
    defs = {'M_a': {'basecolor': 'a@1k.ktx2'}, 'M_b': {'basecolor': 'b.ktx2'}, 'M_c': {'normal': 'c.ktx2'}}
    assert texture_problems(['a@1k.ktx2', 'a@2k.ktx2', 'b.ktx2', 'c.ktx2'], defs, {'M_a'}, "x('M_c')") == (['M_b'], ['a@2k.ktx2', 'b.ktx2'])


INDICES = """async names => {
  const { MeshoptDecoder: M } = await import('/vendor/three-0.184.0/addons/libs/meshopt_decoder.module.js'); await M.ready;
  const kinds = { 5121: Uint8Array, 5123: Uint16Array, 5125: Uint32Array }, bad = []; let parts = 0;
  for (const name of names) {
    const file = await (await fetch('/' + name.split('/').map(encodeURIComponent).join('/'))).arrayBuffer(), head = new DataView(file), size = head.getUint32(12, true);
    const g = JSON.parse(new TextDecoder().decode(new Uint8Array(file, 20, size))), views = {};
    // 壓縮過的先解開
    const bytes = i => views[i] ??= (() => {
      const v = g.bufferViews[i], x = v.extensions?.EXT_meshopt_compression, from = x ?? v, raw = new Uint8Array(file, 28 + size + (from.byteOffset ?? 0), from.byteLength);
      if (!x) return raw.slice();
      const out = new Uint8Array(x.count * x.byteStride); M.decodeGltfBuffer(out, x.count, x.byteStride, raw, x.mode, x.filter); return out;
    })();
    for (const mesh of g.meshes ?? []) for (const p of mesh.primitives) {
      parts++;
      if (p.indices === undefined) continue;
      const a = g.accessors[p.indices], list = new kinds[a.componentType](bytes(a.bufferView).buffer, a.byteOffset ?? 0, a.count);
      const top = list.reduce((m, v) => Math.max(m, v), -1), points = Math.min(...Object.values(p.attributes).map(k => g.accessors[k].count));
      if (!(top < points)) bad.push(`${name} 的 ${mesh.name}：最大索引 ${top}，頂點 ${points} 個`);
    }
  }
  return { bad, parts };
}"""


def test_every_index_points_at_a_vertex(page, base_url):
    """全部模型檔（外殼、家具、碰撞、素色替身、遠景）：每個索引都要小於頂點數。超出範圍時，有的手機會整批不畫。"""
    page.goto(f'{base_url}tours/index.json')
    names = sorted(p.relative_to(SITE).as_posix() for p in SITE.rglob('*.glb'))
    got = page.evaluate(INDICES, names)
    print(len(names), '個模型檔', got['parts'], '個零件')
    assert got['parts'] >= len(names) > 0
    assert not got['bad'], '索引超出範圍：' + '；'.join(got['bad'])
