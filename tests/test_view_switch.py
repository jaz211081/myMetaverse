"""「VR 實景」（360 度照片）和「3D 場景」互相切換：位置與方向、沒有照片的空間、載入失敗、連按、手機直橫式、記憶體、上一頁。

房間是程式產生的假房間（尺寸自編）。真實房子的每一點用 tools/check_view_switch.py 在本機量。
"""
import math
import re

import pytest

from conftest import SITE, photos_only, wait_node
from test_space3d import EYE, MEMORY, PITCH, POS, SHOWN, SKY, SPACES, YAW, frames, make_tour, navigate, rest, serve

BTN = '#viewBtn'
IDLE = "document.querySelector('#viewBtn').getAttribute('aria-busy') !== 'true' && !document.querySelector('#fade').classList.contains('on')"
MARKS = "(() => { const m = document.querySelector('a-scene').object3D.children.find(o => o.name === 'photo-marks'); return !!m && m.visible; })()"
PHONES = {'直式': {'width': 412, 'height': 923}, '橫式': {'width': 923, 'height': 412}, '小手機': {'width': 360, 'height': 640}}


def no_errors(page):
    # 假房間設成 ready 一定會有這句提醒（正式資料不准這樣），其他錯誤都不行
    assert [e for e in page.errors if 'generator 是測試用的假房間' not in e] == []


def ready_tour(**kw):
    """每張照片的正中央朝不同方向（panoYaw），換照片時角度算錯就會露餡。"""
    t, a, b, c, d = make_tour(status='ready', **kw)
    for id_, yaw in ((a, 37.5), (b, -128.3), (c, 171.2)):
        t['nodes'][id_]['panoYaw'] = yaw
    t['nodes'][a]['initialView'] = {'yaw': 90 + 37.5, 'pitch': 0}       # 房子裡仍朝 +x
    return t, a, b, c, d


def open_at(page, base_url, t, node, view='3d', extra=''):
    serve(page, t)
    page.goto(f'{base_url}?node={node}' + (f'&view={view}' if view else '') + extra)
    wait_node(page, node)
    frames(page)


def switch(page, view, node=None):
    page.click(BTN)
    page.wait_for_function(f"document.documentElement.dataset.view === '{view}' && {IDLE}", timeout=30000)
    if node:
        wait_node(page, node)
    frames(page)


def heading(page, t):
    """看的方向在房子裡是幾度（向右為正，0 = 朝 -Z），照片與 3D 用同一把尺；第二個是俯仰。"""
    node = page.evaluate('document.documentElement.dataset.node')
    world = -math.degrees(page.evaluate(YAW))
    if page.evaluate("document.documentElement.dataset.view") == 'pano':
        world += 90 - t['nodes'][node].get('panoYaw', 0)
    return world, math.degrees(page.evaluate(PITCH))


def apart_deg(a, b):
    return abs((a - b + 180) % 360 - 180)


def look(page, yaw, pitch):
    page.evaluate(f"{YAW} = {math.radians(-yaw)}; {PITCH} = {math.radians(pitch)}")
    frames(page)


def test_every_spot_round_trip(page, base_url, capsys):
    """對照表每一點：3D → 照片 → 3D，位置與方向都要回到原本那裡。"""
    t, a, b, c, _ = ready_tour()
    lines = []
    for node, (yaw, pitch) in zip((a, b, c), ((12.34, -9), (-150.6, 14), (95.2, 0))):
        page.unroute('**/tour.json*')
        open_at(page, base_url, t, node)
        look(page, yaw, pitch)
        switch(page, 'pano', node)
        assert page.evaluate(SKY) and not page.evaluate(SHOWN)
        there = heading(page, t)
        switch(page, '3d', node)
        assert page.evaluate(SHOWN) and not page.evaluate(SKY)
        back, at = heading(page, t), page.evaluate(POS)
        turn = max(apart_deg(there[0], yaw), abs(there[1] - pitch), apart_deg(back[0], yaw), abs(back[1] - pitch))
        off = math.dist(at, t['nodes'][node]['eye'])
        lines.append(f'{node}：位置差 {off * 100:.2f} 公分，方向差 {turn:.4f} 度')
        assert turn < 0.05 and off < 0.02
    no_errors(page)
    with capsys.disabled():
        print('\n  ' + '\n  '.join(lines))


LENS = """(() => { const c = document.querySelector('#camera').object3D; c.updateMatrixWorld(); const e = c.matrixWorld.elements;
  return { at: c.position.toArray(), up: [e[4], e[5], e[6]] }; })()"""


def test_3d_starts_at_the_photo_lens_and_rises_when_walking(page, base_url):
    """從照片切到 3D：先停在拍照的高度和傾斜，畫面才對得上；一開始走才平順回到站立高度。"""
    t, a, *_ = ready_tour()
    n = t['nodes'][a]
    x, y, z = n['eye']
    tilt = math.radians(2)
    n.update(photoEye=[x + 0.1, 0.4, z], photoUp=[math.sin(tilt), 0, math.cos(tilt)])      # 貼近地面拍，相機向一側歪 2 度
    open_at(page, base_url, t, a, view=None)
    switch(page, '3d')
    low = page.evaluate(LENS)
    assert low['at'] == pytest.approx([x + 0.1, 0.4, z], abs=0.001)
    # 照片正中央朝房子的 -Z（panoYaw）：鏡頭朝那裡、不俯仰時，真正的「上」在畫面裡要偏右 2 度
    look(page, 0, 0)
    seen = page.evaluate("""() => { const c = document.querySelector('#camera').object3D; c.updateMatrixWorld();
      const v = new THREE.Vector3(0, 1, 0).transformDirection(c.matrixWorld.clone().invert()); return [v.x, v.y, v.z]; }""")
    yaw = math.radians(n['panoYaw'])       # 看 -Z 時，圖片座標的「右」就是畫面的右，再轉 panoYaw
    assert seen == pytest.approx([math.sin(tilt) * math.cos(yaw), math.cos(tilt), -math.sin(tilt) * math.sin(yaw)], abs=0.002)
    page.wait_for_timeout(300)
    assert page.evaluate(LENS)['at'][1] == pytest.approx(0.4, abs=0.001), '站著不動、只轉頭：不升高'
    heights = page.evaluate("""() => new Promise(done => { const c = document.querySelector('#camera').object3D, out = [], end = performance.now() + 2500;
      document.dispatchEvent(new KeyboardEvent('keydown', { code: 'KeyW', key: 'w', bubbles: true })); setTimeout(() => document.dispatchEvent(new KeyboardEvent('keyup', { code: 'KeyW', key: 'w', bubbles: true })), 200);
      const f = () => { out.push(c.position.y); performance.now() < end ? requestAnimationFrame(f) : done(out); }; f(); })""")
    assert heights[-1] == pytest.approx(EYE, abs=0.01) and all(b >= a - 1e-6 for a, b in zip(heights, heights[1:])), '放開也會升到底，不會上下跳'
    assert any(0.5 < h < 1.4 for h in heights), '慢慢升，不是一下跳上去'
    assert page.evaluate(LENS)['up'][1] > 0 and abs(math.hypot(*page.evaluate(LENS)['up']) - 1) < 1e-6
    no_errors(page)


def low_lens(t, *nodes, high=0.4):
    """這幾站的照片都在比站著低的地方拍。"""
    for id_ in nodes:
        x, _, z = t['nodes'][id_]['eye']
        t['nodes'][id_].update(photoEye=[x + 0.1, high, z], photoUp=[0, 0, 1])


def photo_height(page, on):
    """不管 config.js 目前寫哪一種，這一題都用指定的那一種。"""
    text = (SITE / 'js/config.js').read_text(encoding='utf-8')
    text, n = re.subn(r'startAtPhotoHeight: (true|false)', f'startAtPhotoHeight: {str(on).lower()}', text)
    assert n == 1
    page.route('**/js/config.js*', lambda r: r.fulfill(content_type='text/javascript', body=text))


def test_3d_opened_directly_also_starts_at_the_photo_lens(page, base_url):
    """直接打開 3D、在 3D 裡換站：也停在那一站拍照的位置；走了才回到站立高度，停下來不降回去。沒有量過的站直接站著。"""
    t, a, b, c, _ = ready_tour()
    photo_height(page, True)
    low_lens(t, a, b)
    open_at(page, base_url, t, a)
    assert page.evaluate(LENS)['at'] == pytest.approx(t['nodes'][a]['photoEye'], abs=0.001)
    look(page, 120, 10)
    page.wait_for_timeout(300)
    assert page.evaluate(LENS)['at'] == pytest.approx(t['nodes'][a]['photoEye'], abs=0.001), '站著轉頭不算走'
    navigate(page, b)
    assert page.evaluate(LENS)['at'] == pytest.approx(t['nodes'][b]['photoEye'], abs=0.001), '換站：停在新的那一站拍照的位置'
    page.keyboard.down('w')
    page.wait_for_timeout(200)
    page.keyboard.up('w')
    page.wait_for_function(f"{LENS}.at[1] > {EYE - 0.01}")
    page.wait_for_timeout(300)
    assert page.evaluate(POS)[1] == pytest.approx(EYE, abs=0.01), '停下來不降回去'
    navigate(page, c)
    assert page.evaluate(POS)[1] == pytest.approx(EYE, abs=0.01), '沒有 photoEye 的站直接站著'
    no_errors(page)


def test_photo_height_can_be_turned_off(page, base_url):
    """config.js 的 startAtPhotoHeight 改成 false：直接打開 3D、換站都站著；從照片切過來照樣先停在拍照的位置。"""
    photo_height(page, False)
    t, a, b, *_ = ready_tour()
    low_lens(t, a, b)
    open_at(page, base_url, t, a, view='3d')
    assert page.evaluate(POS)[1] == pytest.approx(EYE, abs=0.01)
    navigate(page, b)
    assert page.evaluate(POS)[1] == pytest.approx(EYE, abs=0.01)
    open_at(page, base_url, t, a, view=None)
    switch(page, '3d')
    assert page.evaluate(LENS)['at'] == pytest.approx(t['nodes'][a]['photoEye'], abs=0.001)
    no_errors(page)


@pytest.mark.parametrize('first', ['pano', '3d'])
def test_reduced_motion_tap_stands_up_at_once(browser, base_url, first):
    """系統開「減少動態」：點地板是直接移過去，鏡頭也要馬上回到站立高度，不可以停在拍照的高度。"""
    t, a, *_ = ready_tour(eye=(4.5, EYE, -2))        # 四周 0.9 公尺都空著
    low_lens(t, a, high=0.9)
    context = browser.new_context(viewport={'width': 800, 'height': 600}, reduced_motion='reduce')
    try:
        page = context.new_page()
        page.errors = []
        page.on('pageerror', lambda e: page.errors.append(str(e)))
        photo_height(page, True)
        open_at(page, base_url, t, a, view=None if first == 'pano' else '3d')
        if first == 'pano':
            switch(page, '3d')
        assert page.evaluate(POS)[1] == pytest.approx(0.9, abs=0.001)
        page.keyboard.press('h')                      # 門的標記收起來，才不會點到門
        look(page, -30, -50)                         # 正中央是腳前 0.75 公尺的地板
        was = page.evaluate(POS)
        page.mouse.click(400, 300)
        page.wait_for_function(f"Math.hypot({POS}[0] - {was[0]}, {POS}[2] - {was[2]}) > 0.3")
        frames(page)
        assert page.evaluate(LENS)['at'][1] == pytest.approx(EYE, abs=0.01), '停在拍照的高度'
        assert page.evaluate(LENS)['up'][1] == pytest.approx(math.cos(page.evaluate(PITCH)), abs=0.001), '畫面不可以歪'
        no_errors(page)
    finally:
        context.close()


@pytest.mark.parametrize('first, high', [('3d', EYE), ('pano', 0.4)])
def test_headset_height_is_unchanged(page, base_url, first, high):
    """直接打開 3D 再戴眼鏡：照站立高度，不停在拍照的位置。從照片切過來再戴：和原本一樣。"""
    t, a, *_ = ready_tour()
    low_lens(t, a)
    open_at(page, base_url, t, a, view=None if first == 'pano' else '3d')
    if first == 'pano':
        switch(page, '3d')
    page.evaluate("document.querySelector('a-scene').addState('vr-mode')")
    page.wait_for_timeout(500)
    assert page.evaluate(POS)[1] == pytest.approx(high, abs=0.01)
    no_errors(page)


def test_goes_to_nearest_photo_in_same_space(page, base_url):
    t, a, _, c, _ = ready_tour()
    t['nodes'][c]['eye'] = [2.2, EYE, -3.3]
    open_at(page, base_url, t, a)
    look(page, -30, 0)
    page.evaluate("document.querySelector('#camera').object3D.position")
    page.keyboard.down('w')
    page.wait_for_timeout(500)
    page.keyboard.up('w')
    x, _, z = rest(page)
    near = min((a, c), key=lambda n: math.dist((x, z), t['nodes'][n]['eye'][::2]))
    switch(page, 'pano', near)
    assert apart_deg(heading(page, t)[0], -30) < 0.05
    no_errors(page)


def test_button_says_where_it_goes(page, base_url):
    t, a, _, _, d = ready_tour()
    open_at(page, base_url, t, a)
    assert page.inner_text(f'{BTN} b') == '切到 VR 實景'
    switch(page, 'pano')
    assert page.inner_text(f'{BTN} b') == '切到 3D 場景'
    page.unroute('**/tour.json*')
    open_at(page, base_url, t, d)                    # 有照片、沒有 3D 的地方
    assert page.inner_text(f'{BTN} small') == '這裡還沒有 3D 場景'
    page.click(BTN, force=True)                      # 變暗的按鈕照樣按得到，會說明原因
    assert page.inner_text('#toast') == '這裡還沒有 3D 場景' and page.evaluate(SKY)
    no_errors(page)


def test_space_without_photo_names_the_nearest(page, base_url):
    """走進沒有照片的空間：按鈕先說會到哪裡，到了再說明一次。"""
    t, a, b, c, _ = ready_tour(eye=(4.5, EYE, -2))
    for k in ('space', 'eye', 'panoYaw'):
        t['nodes'][b].pop(k)
    t['nodes'][a]['exits'] = [{'to': c, 'yaw': 0}]
    del t['nodes'][c]['space'], t['nodes'][c]['eye'], t['nodes'][c]['panoYaw']
    open_at(page, base_url, t, a)
    page.wait_for_function(f"{SPACES}.includes('space:test-b')")
    page.keyboard.down('w')
    page.wait_for_function(f"{POS}[0] > 7.5")
    page.keyboard.up('w')
    label = t['nodes'][a]['label']
    page.wait_for_function(f"document.querySelector('{BTN} small').textContent === '這裡沒有照片，到「{label}」'")
    switch(page, 'pano', a)
    assert page.inner_text('#toast') == f'剛才的位置沒有實景照片，這是最近的「{label}」'
    no_errors(page)


def test_failed_3d_stays_on_photo(page, base_url):
    t, a, *_ = ready_tour()
    del t['spaces']['test-a']['generator']           # 檔案不存在：外殼 404
    open_at(page, base_url, t, a, view=None)
    look(page, 33, 0)
    before = page.evaluate(YAW)
    page.click(BTN)
    page.wait_for_function("document.querySelector('#toast').textContent.includes('載不進來')")
    assert page.evaluate(SKY) and not page.evaluate(SHOWN) and page.evaluate(YAW) == before
    assert 'view=' not in page.url and page.inner_text(f'{BTN} b') == '切到 3D 場景'
    assert not page.evaluate("document.querySelector('#fade').classList.contains('on')")


def test_failed_photo_stays_in_3d(page, base_url):
    t, a, *_ = ready_tour()
    page.route('**/pano/**', lambda r: r.abort())
    open_at(page, base_url, t, a)
    page.click(BTN)
    page.wait_for_function("document.querySelector('#toast').textContent.includes('載不進來')")
    assert page.evaluate(SHOWN) and 'view=3d' in page.url
    x = page.evaluate(POS)[0]
    page.keyboard.down('w')
    page.wait_for_function(f'{POS}[0] > {x + 0.1}')     # 還能走
    page.keyboard.up('w')


def test_photo_stays_up_with_progress_while_3d_loads(page, base_url):
    t, a, *_ = ready_tour()
    open_at(page, base_url, t, a, view=None)
    held = []
    page.route('**/space3d/index.js', lambda r: r.continue_() if held else held.append(r))      # 只扣第一次：程式檔先下載進快取，import 時會再要一次
    page.click(BTN)
    page.wait_for_function(f"document.querySelector('{BTN}').getAttribute('aria-busy') === 'true'")
    page.wait_for_timeout(300)
    assert '3D 場景載入中' in page.inner_text(BTN) and page.evaluate(SKY)
    assert not page.evaluate("document.querySelector('#fade').classList.contains('on')")
    held[0].continue_()
    page.wait_for_function(f"document.documentElement.dataset.view === '3d' && {IDLE}")
    no_errors(page)


def test_leaving_while_3d_loads_cancels(page, base_url):
    t, a, b, *_ = ready_tour()
    open_at(page, base_url, t, a, view=None)
    held = []
    page.route('**/space3d/index.js', lambda r: r.continue_() if held else held.append(r))      # 只扣第一次：程式檔先下載進快取，import 時會再要一次
    page.click(BTN)
    page.wait_for_function(f"document.querySelector('{BTN}').getAttribute('aria-busy') === 'true'")
    page.evaluate(f"import('/js/core/events.js').then(m => m.emit('navigate', {{ to: {b!r}, via: 'teleport' }}))")
    wait_node(page, b)
    held[0].continue_()
    page.wait_for_function(IDLE)
    page.wait_for_timeout(800)
    assert page.evaluate(SKY) and page.evaluate(SPACES) == [], '先載好的 3D 要放掉'
    switch(page, '3d', b)
    no_errors(page)


def test_mashing_the_button(page, base_url):
    t, a, *_ = ready_tour()
    open_at(page, base_url, t, a)
    for _ in range(4):
        page.evaluate(f"for (let i = 0; i < 6; i++) document.querySelector('{BTN}').click()")
        page.wait_for_timeout(250)
    page.wait_for_function(IDLE)
    page.wait_for_timeout(500)
    page.wait_for_function(IDLE)
    view = page.evaluate('document.documentElement.dataset.view')
    assert page.evaluate(SHOWN) is (view == '3d') and page.evaluate(SKY) is (view == 'pano')
    switch(page, 'pano' if view == '3d' else '3d', a)
    no_errors(page)


def test_twenty_round_trips_keep_memory(page, base_url):
    t, a, *_ = ready_tour(eye=(4.5, EYE, -2))        # 靠近門口，隔壁才會載
    open_at(page, base_url, t, a)
    page.wait_for_function(f"{SPACES}.length === 2")
    seen = {'pano': [], '3d': []}
    look(page, 77.7, 5)
    for i in range(20):
        view = 'pano' if i % 2 == 0 else '3d'
        switch(page, view, a)
        if view == '3d':
            page.wait_for_function(f"{SPACES}.length === 2")
            frames(page, 5)
        else:
            assert page.evaluate(SPACES) == ['space:test-a'], '隔壁要釋放'
        seen[view].append(tuple(page.evaluate(MEMORY)))
    for view, m in seen.items():
        assert m[-1] == m[1], f'{view}：{m}'
    yaw, pitch = heading(page, t)
    assert apart_deg(yaw, 77.7) < 0.05 and abs(pitch - 5) < 0.05, '來回切不能越來越偏'
    no_errors(page)


def test_changing_room_in_photos_releases_3d(page, base_url):
    t, a, b, *_ = ready_tour()
    open_at(page, base_url, t, a)
    switch(page, 'pano', a)
    page.evaluate(f"import('/js/core/events.js').then(m => m.emit('navigate', {{ to: {b!r}, via: 'teleport' }}))")
    wait_node(page, b)
    assert page.evaluate(SKY), '選了照片，換房後還是照片'
    page.wait_for_function(f"{SPACES}.length === 0")
    switch(page, '3d', b)
    no_errors(page)


def test_url_and_back_button(page, base_url):
    t, a, *_ = ready_tour()
    open_at(page, base_url, t, a)
    n = page.evaluate('history.length')
    for view in ('pano', '3d', 'pano'):
        switch(page, view, a)
        assert ('view=3d' in page.url) is (view == '3d')
    assert page.evaluate('history.length') == n + 1, '來回切只多一筆'
    page.go_back()
    page.wait_for_function(f"document.documentElement.dataset.view === '3d' && {IDLE}")
    assert 'view=3d' in page.url
    page.go_forward()
    page.wait_for_function(f"document.documentElement.dataset.view === 'pano' && {IDLE}")
    page.reload()
    wait_node(page, a)
    assert page.evaluate(SKY)
    switch(page, '3d', a)
    no_errors(page)


def test_site_opens_on_photo(page, base_url):
    """3D 做好了，網站預設仍先開照片；按了才下載 3D。"""
    t, a, *_ = ready_tour()
    seen = []
    page.on('request', lambda r: seen.append(r.url))
    open_at(page, base_url, t, a, view=None)
    assert page.evaluate(SKY) and not [u for u in seen if '/space3d/' in u]
    assert page.inner_text(f'{BTN} b') == '切到 3D 場景' and page.inner_text(f'{BTN} small') == ''
    switch(page, '3d', a)
    assert 'view=3d' in page.url and page.evaluate(SHOWN)
    no_errors(page)


def test_draft_spaces_survive_reload(page, base_url):
    t, a, *_ = make_tour()                           # 草稿空間：只有 ?view=3d 看得到
    open_at(page, base_url, t, a)
    switch(page, 'pano', a)
    assert 'view=' not in page.url and 'draft=1' in page.url
    page.reload()
    wait_node(page, a)
    switch(page, '3d', a)
    assert 'view=3d' in page.url and 'draft' not in page.url
    page.unroute('**/tour.json*')
    open_at(page, base_url, t, a, view=None)         # 一般訪客碰不到草稿
    assert page.inner_text(f'{BTN} small') == '這裡還沒有 3D 場景'


def mark_on_screen(page, eye):
    """地上記號的螢幕位置：把鏡頭轉過去，記號就在畫面正中央。"""
    x, y, z = page.evaluate(POS)
    dx, dz = eye[0] - x, eye[2] - z
    look(page, math.degrees(math.atan2(dx, -dz)), -math.degrees(math.atan2(y, math.hypot(dx, dz))))
    box = page.locator('a-scene canvas').bounding_box()
    return box['x'] + box['width'] / 2, box['y'] + box['height'] / 2


def test_floor_mark_opens_that_photo(page, base_url):
    t, a, _, c, _ = ready_tour(eye=(4.6, EYE, -1))
    open_at(page, base_url, t, a)
    page.wait_for_function(MARKS)
    page.mouse.click(*mark_on_screen(page, t['nodes'][c]['eye']))
    page.wait_for_function("document.documentElement.dataset.view === 'pano'")
    wait_node(page, c)
    page.wait_for_function(f'Math.abs({PITCH}) < 0.01')      # 視線轉回水平
    no_errors(page)


def test_floor_marks_hide_and_fade(page, base_url):
    t, a, _, c, _ = ready_tour()
    del t['nodes'][c]['space'], t['nodes'][c]['eye'], t['nodes'][c]['panoYaw']
    t['nodes'][a]['exits'] = []
    open_at(page, base_url, t, a)
    page.wait_for_function(MARKS)
    calls = "document.querySelector('a-scene').renderer.info.render.calls"
    look(page, 0, -60)
    shown = page.evaluate(calls)
    page.keyboard.press('h')
    page.wait_for_function(f'!{MARKS}')
    frames(page)
    assert shown - page.evaluate(calls) <= 1, '全部記號只多一次繪製'
    page.keyboard.press('h')
    page.wait_for_function(MARKS)
    no_errors(page)


@pytest.mark.parametrize('size', PHONES.values(), ids=PHONES)
def test_phone_layout(browser, base_url, size):
    """手機：按鈕夠大、不碰到選單、聊天、搖桿（面板都打開時也一樣），手指點得到。"""
    ctx = browser.new_context(viewport=size, has_touch=True, is_mobile=True)
    page = ctx.new_page()
    try:
        t, a, *_ = ready_tour()
        t['nodes'][a]['label'] = '名字很長的一樓廚房後面'
        page.add_init_script("localStorage.setItem('myMetaverse:joystick', '1')")
        open_at(page, base_url, t, a)
        page.tap('#teleportBtn')
        page.tap('#aiBtn')
        for view in ('3d', 'pano'):
            rects = page.evaluate("""['viewBtn', 'teleportBtn', 'hideBtn', 'teleportPanel', 'aiBtn', 'aiWindow', 'joystick']
                .map(id => { const r = document.getElementById(id).getBoundingClientRect(); return [id, r.left, r.top, r.right, r.bottom]; })""")
            _, l, top, r, b = rects[0]
            assert r - l >= 44 and b - top >= 44 and l >= 0 and r <= size['width'] and b <= size['height']
            for id_, l2, t2, r2, b2 in rects[1:]:
                assert r2 == l2 or not (l < r2 and l2 < r and top < b2 and t2 < b), f'壓到 {id_}'
            if view == '3d':
                page.tap(BTN)
                page.wait_for_function(f"document.documentElement.dataset.view === 'pano' && {IDLE}")
    finally:
        ctx.close()


def test_touch_looking_down_is_levelled_on_photo(browser, base_url):
    """手指拖照片只能左右轉：低著頭切過去，要自己轉回水平，不然會卡在看地板。"""
    ctx = browser.new_context(viewport=PHONES['直式'], has_touch=True, is_mobile=True)
    page = ctx.new_page()
    try:
        t, a, *_ = ready_tour()
        open_at(page, base_url, t, a)
        page.touchscreen.tap(200, 300)               # 先用手指碰過畫面
        rest(page)
        look(page, 50, -45)
        page.tap(BTN)
        page.wait_for_function(f"document.documentElement.dataset.view === 'pano' && Math.abs({PITCH}) < 0.01")
        assert apart_deg(heading(page, t)[0], 50) < 0.05
    finally:
        ctx.close()


def test_no_button_without_3d_or_when_editing(page, base_url):
    t = photos_only()
    serve(page, t)
    page.goto(f"{base_url}?node={t['start']}")
    wait_node(page, t['start'])
    assert not page.is_visible(BTN)
    t, a, *_ = ready_tour()
    open_at(page, base_url, t, a, extra='&edit=1')
    assert not page.is_visible(BTN)


def test_vr_headset_mode_still_enters_and_leaves(page, base_url):
    """眼鏡模式：照片照舊；3D 進去後地上記號收起來（眼鏡裡點不到），出來再顯示。"""
    t, a, *_ = ready_tour()
    open_at(page, base_url, t, a)
    page.wait_for_function(MARKS)
    scene = "document.querySelector('a-scene')"
    page.evaluate(f"{scene}.addState('vr-mode')")
    page.wait_for_function(f'!{MARKS}')
    page.evaluate(f"{scene}.removeState('vr-mode')")
    page.wait_for_function(MARKS)
    no_errors(page)
