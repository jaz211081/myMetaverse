"""手機左下角的走路搖桿：手機的 3D 畫面預設出現，用真的多點觸控事件操作。

房間是程式產生的假房間（尺寸自編）。
"""
import math

import pytest

from conftest import wait_node
from test_space3d import EYE, PITCH, POS, YAW, enter, frames, make_tour, navigate, rest
from test_view_switch import open_at, ready_tour, switch

WALK = 1.4                # 走路速度（controls.js）
STICK = '#joystick'
PORTRAIT, LANDSCAPE = {'width': 390, 'height': 844}, {'width': 844, 'height': 390}


class Fingers:
    """好幾根手指：每次都把還按著的全部送出去，和真的手機一樣。"""
    def __init__(self, page):
        self.cdp, self.down = page.context.new_cdp_session(page), {}

    def send(self, type_, down=None):
        points = self.down if down is None else down
        self.cdp.send('Input.dispatchTouchEvent', {'type': type_, 'touchPoints': [{'id': i, 'x': x, 'y': y} for i, (x, y) in points.items()]})

    def press(self, i, x, y):
        self.down[i] = (x, y)
        self.send('touchStart')

    def move(self, i, x, y):
        self.down[i] = (x, y)
        self.send('touchMove')

    def lift(self, i):
        self.send('touchEnd', {i: self.down.pop(i)})          # 只放開這一根（touchEnd 帶的是被放開的手指），別根還按著

    def cancel(self):
        self.down = {}
        self.send('touchCancel')


@pytest.fixture
def phone(browser):
    made = []

    def start(size=PORTRAIT, **kw):
        context = browser.new_context(**({'viewport': size, 'has_touch': True, 'is_mobile': True} | kw))
        made.append(context)
        page = context.new_page()
        page.errors = []
        page.on('pageerror', lambda e: page.errors.append(str(e)))
        return page
    yield start
    for c in made:
        c.close()


def middle(page):
    r = page.locator(STICK).bounding_box()
    return r['x'] + r['width'] / 2, r['y'] + r['height'] / 2


def start_room(page, base_url, **kw):
    t, a, b, c, d = make_tour(eye=(4.7, EYE, -2.2), yaw=0, **kw)          # 四周一公尺都沒有東西擋
    enter(page, base_url, t, a)
    return t, a, b, c, d


def stays(page):
    """已經停了：再等一下位置也不變。"""
    was = rest(page)
    page.wait_for_timeout(300)
    assert page.evaluate(POS) == was, '應該停住，卻還在走'
    return was


def test_shown_on_phone_walks_and_stops(page, phone, base_url):
    """手機的 3D 一打開就有；往上推往前走，放開就停、圓鈕回到中間。照片裡沒有。"""
    page = phone()
    t, a, b, c, d = start_room(page, base_url)
    assert page.is_visible(STICK)
    x, y = middle(page)
    f = Fingers(page)
    was = page.evaluate(POS)
    f.press(1, x, y)
    f.move(1, x, y - 42)
    page.wait_for_function(f'{POS}[2] < {was[2] - 0.4}')
    f.lift(1)
    now = stays(page)
    assert abs(now[0] - was[0]) < 0.02, '往前推要直直走'
    assert page.evaluate(f"document.querySelector('{STICK} i').style.transform") in ('translate(0px, 0px)', 'translate(0px)')
    navigate(page, d)
    assert not page.is_visible(STICK), '沒有 3D 的地方不需要搖桿'
    assert page.errors == []


@pytest.mark.parametrize('dx, dy', [(0, -1), (1, 0), (-1, 0), (0, 1), (0.7071, -0.7071)], ids=['前', '右', '左', '後', '右前'])
def test_direction_follows_the_view(phone, base_url, dx, dy):
    """推的方向以目前看的方向為前，可以斜走。"""
    page = phone()
    start_room(page, base_url)
    page.evaluate(f'{YAW} = 0.6')
    x, y = middle(page)
    f = Fingers(page)
    was = page.evaluate(POS)
    f.press(1, x, y)
    f.move(1, x + dx * 42, y + dy * 42)
    page.wait_for_function(f'Math.hypot({POS}[0] - {was[0]}, {POS}[2] - {was[2]}) > 0.35')
    now = page.evaluate(POS)
    f.lift(1)
    want = 0.6 - math.atan2(dx, -dy)               # 往左轉是正的
    went = math.atan2(was[0] - now[0], was[2] - now[2])
    assert abs((went - want + math.pi) % (2 * math.pi) - math.pi) < 0.05


def test_half_push_walks_half_as_fast(phone, base_url):
    """推得淺走得慢，推到底是平常的走路速度，推出圓盤也不會更快。"""
    page = phone()
    start_room(page, base_url)
    steps = page.evaluate("""async () => {
      const { createControls } = await import('/js/viewer/space3d/controls.js'), THREE = window.THREE, out = [];
      for (const y of [0.5, 1, 3]) {
        const rig = new THREE.Object3D(), look = { yaw: new THREE.Object3D(), pitch: new THREE.Object3D() };
        const collision = { ground: () => null, move: (p, dx, dz) => { p.x += dx; p.z += dz; return { moved: Math.hypot(dx, dz) }; } };
        const c = createControls({ THREE, canvas: document.createElement('canvas'), rig, look, collision, onTap: () => null });
        c.place(new THREE.Vector3(0, 1.55, 0), 'x'); c.setEnabled(true); c.steer(0, y);
        for (let i = 0; i < 20; i++) c.update(0.05);
        out.push(-rig.position.z); c.setEnabled(false);
      }
      return out; }""")
    assert steps == pytest.approx([WALK / 2, WALK, WALK], abs=0.001)
    x, y = middle(page)
    f = Fingers(page)
    f.press(1, x, y)
    sent = []
    page.expose_function('sent', lambda p: sent.append(p))
    page.evaluate("import('/js/core/events.js').then(m => m.on('walk', p => window.sent(p)))")
    for far in (21, 42, 200):
        f.move(1, x, y - far)
        page.wait_for_timeout(100)
    f.lift(1)
    assert [round(p['y'], 2) for p in sent[:3]] == [0.5, 1, 1]


def test_finger_leaves_the_pad(phone, base_url):
    """拇指滑出圓盤外還是跟著，直到放開。"""
    page = phone()
    start_room(page, base_url)
    x, y = middle(page)
    f = Fingers(page)
    was = page.evaluate(POS)
    f.press(1, x, y)
    for k in (30, 90, 200, 320):
        f.move(1, x + k * 0.2, y - k)
    page.wait_for_function(f'{POS}[2] < {was[2] - 0.4}')
    f.move(1, x + 250, y)                          # 在圓盤外改往右
    side = page.evaluate(POS)[0]
    page.wait_for_function(f'{POS}[0] > {side + 0.3}')
    f.lift(1)
    stays(page)


def test_walk_and_turn_together(phone, base_url):
    """左手推著走，右手同時滑畫面轉頭：各管各的，不縮放、不捲動；右手放開後左手還在走。"""
    page = phone()
    start_room(page, base_url)
    x, y = middle(page)
    f = Fingers(page)
    was = page.evaluate(POS)
    f.press(1, x, y)
    f.move(1, x, y - 20)
    f.press(2, 300, 400)
    yaw = page.evaluate(YAW)
    for k in range(1, 9):
        f.move(2, 300 - k * 6, 400)
        page.wait_for_timeout(30)
    turned = page.evaluate(YAW)
    assert 40 <= abs(turned - yaw) / math.pi * 390 <= 48.5, '轉多少只看右手（開頭幾 px 用來分辨是點還是拖，不算）'
    f.move(1, x, y - 30)
    page.wait_for_timeout(100)
    assert page.evaluate(YAW) == turned, '推搖桿不可以轉到頭'
    f.lift(2)
    mid = page.evaluate(POS)
    page.wait_for_function(f'Math.hypot({POS}[0] - {mid[0]}, {POS}[2] - {mid[2]}) > 0.15')
    assert math.dist(was, page.evaluate(POS)) > 0.15
    f.lift(1)
    stays(page)
    assert page.evaluate('[visualViewport.scale, scrollX, scrollY]') == [1, 0, 0]


def test_second_finger_tap_does_not_walk_later(phone, base_url):
    """推著搖桿時另一指點到地面：放開搖桿就停，不會自己走去剛才點的地方。沒推時點地面照樣走過去。"""
    page = phone()
    start_room(page, base_url)
    page.evaluate(f'{PITCH} = -0.7')
    x, y = middle(page)
    f = Fingers(page)
    f.press(1, x, y)
    f.move(1, x - 30, y)          # 往左走：右前方地上有拍照點的記號，點到會開照片
    page.wait_for_timeout(200)
    f.press(2, 195, 520)
    f.lift(2)
    page.wait_for_timeout(100)
    f.lift(1)
    was = stays(page)
    page.touchscreen.tap(195, 520)
    page.wait_for_function(f'Math.hypot({POS}[0] - {was[0]}, {POS}[2] - {was[2]}) > 0.2')


def test_touch_on_the_pad_does_not_reach_behind(phone, base_url):
    """點在搖桿上，不會點到後面的門、地面，也不會轉頭。"""
    page = phone()
    start_room(page, base_url)
    page.evaluate(f'{PITCH} = -0.5')
    page.evaluate("window.hits = 0; document.querySelector('a-scene').canvas.addEventListener('pointerdown', () => window.hits++)")
    was, yaw = rest(page), page.evaluate(YAW)
    x, y = middle(page)
    page.touchscreen.tap(x, y)
    page.touchscreen.tap(x + 20, y + 20)
    page.wait_for_timeout(300)
    assert page.evaluate('window.hits') == 0 and page.evaluate(YAW) == yaw
    assert math.dist(was, rest(page)) < 0.1


STOPS = {
    '系統中斷': lambda page, f: f.cancel(),
    '切到別的 App': lambda page, f: page.evaluate("window.dispatchEvent(new Event('blur'))"),
    '鎖屏': lambda page, f: page.evaluate("document.dispatchEvent(new Event('visibilitychange'))"),
    '旋轉手機': lambda page, f: page.set_viewport_size(LANDSCAPE),
    '打開圖片': lambda page, f: page.evaluate("import('/js/core/events.js').then(m => m.emit('image:open', { url: '', alt: '' }))"),
}


@pytest.mark.parametrize('how', STOPS)
def test_interrupted_stops_at_once(phone, base_url, how):
    """走到一半被打斷就停。手指還放在螢幕上滑動也不會再走，要重新按。"""
    page = phone()
    start_room(page, base_url)
    x, y = middle(page)
    f = Fingers(page)
    was = page.evaluate(POS)
    f.press(1, x, y)
    f.move(1, x, y - 20)
    page.wait_for_function(f'{POS}[2] < {was[2] - 0.1}')
    STOPS[how](page, f)
    stays(page)
    if f.down:
        f.move(1, x, y - 40)
        stays(page)
        f.lift(1)
    if how == '打開圖片':
        return
    x, y = middle(page)
    was = page.evaluate(POS)
    f.press(1, x, y)
    f.move(1, x + 40, y)
    page.wait_for_function(f'{POS}[0] > {was[0] + 0.1}')
    f.lift(1)


@pytest.mark.parametrize('dx, dy', [(-130, 0), (0, 130)], ids=['左邊', '下面'])
def test_finger_leaves_the_screen(phone, base_url, dx, dy):
    """滑出圓盤要繼續跟（上面那題）；滑出整個畫面就停，滑回來也不會再走，要重新按。"""
    page = phone()
    start_room(page, base_url)
    x, y = middle(page)
    f = Fingers(page)
    was = page.evaluate(POS)
    f.press(1, x, y)
    f.move(1, x + dx / 8, y + dy / 8)
    page.wait_for_function(f'Math.hypot({POS}[0] - {was[0]}, {POS}[2] - {was[2]}) > 0.1')
    f.move(1, x + dx, y + dy)
    stays(page)
    assert page.evaluate(f"!document.querySelector('{STICK}').classList.contains('held')")
    f.move(1, x, y - 30)
    stays(page)


def overlap(a, b):
    return a['x'] < b['x'] + b['width'] and b['x'] < a['x'] + a['width'] and a['y'] < b['y'] + b['height'] and b['y'] < a['y'] + a['height']


@pytest.mark.parametrize('size', [PORTRAIT, LANDSCAPE], ids=['直拿', '橫拿'])
def test_info_box_is_never_blocked(phone, base_url, size):
    """資訊點在搖桿後面：打開的說明框會避開搖桿；轉頭讓框疊到搖桿上時，框在上面，X 按得到。"""
    page = phone(size)
    t, a, *_ = make_tour(eye=(4.7, EYE, -2.2), yaw=0)
    w, h, half = size['width'], size['height'], math.tan(math.radians(75 / 2))
    spot = [4.7 + (2 * 86 / w - 1) * half * w / h, EYE + (1 - 2 * (h - 92) / h) * half, -3.2]          # 眼前 1 公尺，畫面上正好在搖桿中央
    t['nodes'][a]['infos'] = [{'type': 'text', 'text': '測試說明', 'yaw': 0, 'pitch': 0, 'at': spot}]
    enter(page, base_url, t, a)
    page.evaluate("info => import('/js/core/events.js').then(m => m.emit('info:open', { info, index: 0 }))", t['nodes'][a]['infos'][0])
    page.wait_for_selector('.info-box')
    rest_view(page)
    pad = page.locator(STICK).bounding_box()
    assert not overlap(page.locator('.info-box').bounding_box(), pad), '剛打開的框壓在搖桿上'
    x, y = middle(page)
    for _ in range(30):                            # 轉到 X 正好在搖桿中央
        r = page.locator('.info-tab').bounding_box()
        dx, dy = x - r['x'] - r['width'] / 2, y - r['y'] - r['height'] / 2
        if math.hypot(dx, dy) < 6:
            break
        k = math.radians(75) / size['height'] / 2
        page.evaluate(f'{YAW} += {dx * k}; {PITCH} += {dy * k}')
        frames(page)
    assert math.hypot(dx, dy) < 30
    was = page.evaluate(POS)
    page.touchscreen.tap(r['x'] + r['width'] / 2, r['y'] + r['height'] / 2)
    page.wait_for_function("!document.querySelector('.info-box')")
    assert rest(page) == was, '關框時不可以走動'


def rest_view(page):
    last = None
    while (now := page.evaluate(f'[{YAW}, {PITCH}]')) != last:
        last = now
        frames(page, 4)


def test_fullscreen_image_covers_the_pad(phone, base_url):
    """全螢幕圖片打開時蓋在搖桿上面：按那裡不會走動。"""
    page = phone()
    start_room(page, base_url)
    x, y = middle(page)
    was = rest(page)
    page.evaluate("import('/js/core/events.js').then(m => m.emit('image:open', { url: 'data:image/gif;base64,R0lGODlhAQABAAAAACw=', alt: '' }))")
    page.wait_for_selector('#lightbox[open]')
    assert page.evaluate('([x, y]) => !!document.elementFromPoint(x, y).closest("#lightbox")', [x, y])
    f = Fingers(page)
    f.press(1, x, y)
    f.move(1, x, y - 40)
    page.wait_for_timeout(300)
    f.lift(1)
    assert rest(page) == was


@pytest.mark.parametrize('beside', [False, True], ids=['圖示在搖桿正後面', '圖示露在搖桿旁邊'])
def test_exit_icon_behind_the_pad(phone, base_url, beside):
    """門的圖示轉到搖桿後面：點到的是搖桿，不會換房。露在圓盤外面就照樣點得到。"""
    page = phone()
    _, a, b, *_ = start_room(page, base_url)
    x, y = middle(page)
    tx, ty = (x + 100, y) if beside else (x, y)
    spot = """() => { const c = document.querySelector('a-scene').camera, m = [...document.querySelectorAll('#world [data-kind="exit"]')].map(e => e.object3D.getWorldPosition(new THREE.Vector3()))
      .sort((p, q) => Math.hypot(p.x - 6.1, p.z + 2) - Math.hypot(q.x - 6.1, q.z + 2))[0]; c.updateMatrixWorld(); const s = m.clone().applyMatrix4(c.matrixWorldInverse), v = m.project(c);
      return [(v.x + 1) / 2 * innerWidth, (1 - v.y) / 2 * innerHeight, s.z < 0]; }"""
    page.evaluate(f'{YAW} = -Math.PI / 2')
    frames(page)
    for _ in range(20):
        px, py, front = page.evaluate(spot)
        assert front
        if math.hypot(tx - px, ty - py) < 3:
            break
        k = math.radians(75) / PORTRAIT['height']
        page.evaluate(f'{YAW} += {(tx - px) * k}; {PITCH} += {(ty - py) * k}')
        frames(page)
    assert math.hypot(tx - px, ty - py) < 8
    was = rest(page)
    page.touchscreen.tap(tx, ty)
    if beside:
        wait_node(page, b)
    else:
        page.wait_for_timeout(600)
        assert page.evaluate('document.documentElement.dataset.node') == a and rest(page) == was


def test_address_bar_does_not_stop_the_walk(phone, base_url):
    """手機網址列收起、展開只改畫面高度：繼續走。寬高對調（旋轉）才停。"""
    page = phone()
    start_room(page, base_url)
    x, y = middle(page)
    f = Fingers(page)
    f.press(1, x, y)
    f.move(1, x, y - 12)                          # 慢慢走，才不會先撞到牆
    page.evaluate("window.sizes = 0; window.addEventListener('resize', () => window.sizes++)")
    for height, times in ((PORTRAIT['height'] - 56, 1), (PORTRAIT['height'], 2)):
        page.set_viewport_size({'width': PORTRAIT['width'], 'height': height})
        page.wait_for_function(f'window.sizes >= {times}')
        was = page.evaluate(POS)
        page.wait_for_function(f'{POS}[2] < {was[2] - 0.1}', timeout=10000)
        r = page.locator(STICK).bounding_box()
        assert r['x'] == 24 and round(height - r['y'] - r['height']) == 30, '要一直貼著左下角'
    page.set_viewport_size(LANDSCAPE)
    page.wait_for_function('window.sizes >= 3')
    stays(page)
    r = page.locator(STICK).bounding_box()
    assert r['x'] == 24 and round(LANDSCAPE['height'] - r['y'] - r['height']) == 30
    f.move(1, x, 100)
    stays(page)


def test_hidden_in_photo_and_back(phone, base_url):
    """推著時切到照片：收起來、停住；切回 3D 再出現，而且能走。"""
    page = phone()
    t, a, *_ = ready_tour()
    open_at(page, base_url, t, a)
    x, y = middle(page)
    f = Fingers(page)
    f.press(1, x, y)
    f.move(1, x, y - 20)
    page.wait_for_timeout(200)
    page.evaluate("document.querySelector('#viewBtn').click()")
    page.wait_for_function("document.documentElement.dataset.view === 'pano'")
    assert not page.is_visible(STICK)
    f.lift(1)
    page.wait_for_function("!document.querySelector('#fade').classList.contains('on')")
    switch(page, '3d')
    assert page.is_visible(STICK)
    was = stays(page)
    f.press(1, x, y)
    f.move(1, x, y - 40)
    page.wait_for_function(f'Math.hypot({POS}[0] - {was[0]}, {POS}[2] - {was[2]}) > 0.1')
    f.lift(1)
    assert page.errors == []


def test_not_on_computers_or_in_headsets(page, phone, base_url):
    """電腦（滑鼠）不出現；手機戴上眼鏡時收起來，離開再出現。"""
    start_room(page, base_url)
    assert not page.is_visible(STICK)
    hand = phone()
    start_room(hand, base_url)
    scene = "document.querySelector('a-scene')"
    hand.evaluate(f"{scene}.addState('vr-mode')")
    assert not hand.is_visible(STICK)
    hand.evaluate(f"{scene}.removeState('vr-mode')")
    assert hand.is_visible(STICK)


@pytest.mark.parametrize('old, shown', [('0', True), ('1', True), (None, True)])
def test_old_saved_choice_does_not_hide_it(phone, base_url, old, shown):
    """舊版預設關閉，手機裡可能存著「關」：不算數。只有在這一版自己關掉才記住。"""
    page = phone()
    if old is not None:
        page.add_init_script(f"localStorage.setItem('myMetaverse:joystick', '{old}')")
    _, a, *_ = start_room(page, base_url)
    assert page.is_visible(STICK) == shown
    page.click('#teleportBtn')
    page.uncheck('#stickToggle input')
    assert not page.is_visible(STICK)
    page.reload()
    wait_node(page, a)
    assert not page.is_visible(STICK), '自己關掉的要記住'
    page.click('#teleportBtn')
    page.check('#stickToggle input')
    page.reload()
    wait_node(page, a)
    assert page.is_visible(STICK)


@pytest.mark.parametrize('size', [PORTRAIT, LANDSCAPE, {'width': 360, 'height': 640}], ids=['直拿', '橫拿', '小手機'])
def test_clear_of_edges_and_buttons(phone, base_url, size):
    """離螢幕邊和底部橫條夠遠，不壓到其他按鈕，大小好按；長按不跳選單。"""
    page = phone(size)
    start_room(page, base_url)
    r = page.locator(STICK).bounding_box()
    assert r['width'] >= 110 and r['x'] >= 20 and size['height'] - r['y'] - r['height'] >= 28
    for other in ('#teleportBtn', '#hideBtn', '#aiBtn'):
        o = page.locator(other).bounding_box()
        assert r['x'] + r['width'] <= o['x'] or o['x'] + o['width'] <= r['x'] or r['y'] + r['height'] <= o['y'] or o['y'] + o['height'] <= r['y'], f'壓到 {other}'
    assert page.evaluate(f"!document.querySelector('{STICK}').dispatchEvent(new MouseEvent('contextmenu', {{ bubbles: true, cancelable: true }}))")
    assert page.evaluate(f"!document.querySelector('{STICK}').dispatchEvent(new TouchEvent('touchstart', {{ bubbles: true, cancelable: true }}))")
