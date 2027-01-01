"""每一站照 tour.json 的清單（sees、simple、far）全部載入後，實際下載量不可超過 15 MB。

多列一間 sees 就會多載一間，這裡實際開每一站、等到不再下載，把每個檔案加起來。
隔壁的底色要不要換大圖，是看畫面解析度決定的，所以照手機的畫素比開（橫拿、直拿都量），中途不可以調低，不然會少算。
大小照 GitHub Pages 的送法算：文字檔、程式和模型用 gzip，貼圖和圖片原樣。超過時不要調高上限，先減檔案或減清單。
"""
import functools
import gzip
import os
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

from conftest import SITE, SKIP_DRAWING, tour

LIMIT = 15_000_000
QUIET = 3                                      # 這麼多秒沒有下載，就是載完了
AS_IS = {'.ktx2', '.webp', '.jpg', '.png'}     # 本來就壓過，GitHub Pages 不再壓
TEXT = {'.html', '.js', '.css', '.json', '.svg'}


def stations():
    t = tour()
    return [k for k, n in t['nodes'].items() if t.get('spaces', {}).get(n.get('space'), {}).get('status') == 'ready']


@functools.lru_cache(None)
def sent(path):
    data = (SITE / path).read_bytes()
    if (SITE / path).suffix in TEXT:       # Windows 取出檔案時換行會變成 CRLF，線上送出的是 LF
        data = data.replace(b'\r\n', b'\n')
    return len(data) if (SITE / path).suffix in AS_IS else min(len(data), len(gzip.compress(data, 6)))


# 真的畫一張：每個還沒載到貼圖的材質、畫面上有幾種明暗、WebGL 有沒有出錯
DRAW = """() => {
  const scene = document.querySelector('a-scene'), renderer = scene.renderer, gl = renderer.getContext();
  while (gl.getError() && !gl.isContextLost());
  renderer.setPixelRatio(0.4);                    // 只看有沒有畫出來，不用原尺寸（軟體繪圖一張原尺寸要幾十秒）
  window.drawing = true;
  renderer.render(scene.object3D, scene.camera);
  window.drawing = false;
  const N = 128, c = Object.assign(document.createElement('canvas'), { width: N, height: N }).getContext('2d');
  c.drawImage(renderer.domElement, 0, 0, N, N);
  const d = c.getImageData(0, 0, N, N).data, count = new Map();
  for (let i = 0; i < d.length; i += 4) { const k = d[i] >> 3 << 10 | d[i + 1] >> 3 << 5 | d[i + 2] >> 3; count.set(k, (count.get(k) || 0) + 1); }
  return { error: gl.getError(), lost: gl.isContextLost(), draws: renderer.info.render.calls, colors: count.size, most: Math.max(...count.values()) / N / N, picture: window.keepPicture && renderer.domElement.toDataURL('image/jpeg', 0.85) };
}"""


@pytest.mark.parametrize('screen', [(915, 412), (412, 915)], ids=['landscape', 'portrait'])
@pytest.mark.parametrize('node', stations())
def test_station_download_within_15_mb(browser, base_url, node, screen):
    context = browser.new_context(viewport={'width': screen[0], 'height': screen[1]}, device_scale_factor=2.625, has_touch=True, is_mobile=True)
    try:
        page = context.new_page()
        page.add_init_script(SKIP_DRAWING)                # 只量下載，不用真的畫；抓哪些檔不會變
        flying, last, asked, failed = set(), [time.time()], set(), []

        def begin(r):
            if r.url.startswith(base_url):
                flying.add(r)
                asked.add(unquote(urlsplit(r.url).path).lstrip('/') or 'index.html')
                last[0] = time.time()

        def end(r):
            flying.discard(r)
            last[0] = time.time()

        page.on('request', begin)
        page.on('requestfinished', end)
        page.on('requestfailed', lambda r: (end(r), failed.append(r.url)))
        said = []                                      # 主控台的錯誤和警告
        page.on('pageerror', lambda e: said.append(f'error {e}'))
        page.on('console', lambda m: m.type in ('error', 'warning') and said.append(f'{m.type} {m.text}'))
        page.on('response', lambda r: r.status >= 400 and (end(r.request), failed.append(r.url)))
        page.goto(f'{base_url}?view=3d&quality=high&node={node}', timeout=60000)
        page.wait_for_function("performance.getEntriesByName('space3d:furnished').length", timeout=120000)
        limit = time.time() + 120
        while flying or time.time() - last[0] < QUIET:
            assert time.time() < limit, f'{node} 兩分鐘還沒載完：{[r.url for r in flying][:5]}'
            page.wait_for_timeout(200)
        assert not failed, f'{node} 有檔案載不到，下載量會少算：{failed[:5]}'
        size = {p: sent(p) for p in asked if (SITE / p).is_file()}
        assert any(p.endswith('shell.glb') for p in size), '沒有載到 3D 空間'
        total = sum(size.values())
        if os.environ.get('FILES'): (Path(os.environ['FILES']) / f'{node}_{screen[0]}.txt').write_text('\n'.join(sorted(size)), encoding='utf-8')
        print(f'{node} {total / 1e6:.2f} MB')
        top = '、'.join(f'{p.split("/", 2)[-1]} {b / 1e6:.2f}' for p, b in sorted(size.items(), key=lambda x: -x[1])[:8])
        if screen[0] > screen[1]:                      # 每一站真的畫一張，確認不是空白、沒有出錯
            drawn = page.evaluate(DRAW)
            print(f"{node} 畫了 {drawn['draws']} 次、{drawn['colors']} 種顏色、最多的一種占 {drawn['most']:.0%}；主控台 {len(said)} 則 {said[:6]}")
            assert not drawn['error'] and not drawn['lost'], f'{node} 畫的時候 WebGL 出錯：{drawn}'
            assert drawn['draws'] > 5 and drawn['colors'] > 40 and drawn['most'] < 0.6, f'{node} 畫面幾乎是空白的：{drawn}'
            assert not [s for s in said if s.startswith('error')], f'{node} 主控台有錯誤：{said[:5]}'
        assert total <= LIMIT, f'{node} 首次下載 {total / 1e6:.2f} MB，超過 15 MB。最大的檔案：{top}'
    finally:
        context.close()
