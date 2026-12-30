"""手機的視角：進房視角要套用、手指拖得動、轉橫向不會看地板。涵蓋瀏覽器有沒有「動作感應器權限」功能的各種情況。"""
import pytest

from info_helpers import frames, open_room

PERMISSION = {
    '已允許': "DeviceOrientationEvent.requestPermission = () => Promise.resolve('granted');",
    '還沒允許': "DeviceOrientationEvent.requestPermission = () => Promise.reject(new Error('NotAllowed'));",
    '沒有這個功能': "delete DeviceOrientationEvent.requestPermission;",
}
CAMERA = "document.querySelector('#camera').object3D.rotation.toArray().slice(0, 3).map(v => v * 180 / Math.PI)"


@pytest.fixture(params=PERMISSION.values(), ids=PERMISSION.keys())
def phone(browser, request):
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, has_touch=True, is_mobile=True)
    page = ctx.new_page()
    page.errors = []
    page.on('pageerror', lambda e: page.errors.append(str(e)))
    page.add_init_script(request.param)
    yield page
    ctx.close()


def turn(page, width, height, angle):
    """轉手機：視窗大小與 window.orientation 一起變。"""
    page.context.new_cdp_session(page).send('Emulation.setDeviceMetricsOverride', {
        'width': width, 'height': height, 'deviceScaleFactor': 1, 'mobile': True,
        'screenOrientation': {'type': 'landscapePrimary' if angle else 'portraitPrimary', 'angle': angle}})
    page.wait_for_function(f'window.orientation === {angle} && innerWidth === {width}')
    frames(page)


def drag(page, x, y, dx):
    cdp = page.context.new_cdp_session(page)
    for kind, at in [('touchStart', x), ('touchMove', x + dx / 2), ('touchMove', x + dx), ('touchEnd', None)]:
        cdp.send('Input.dispatchTouchEvent', {'type': kind, 'touchPoints': [] if at is None else [{'x': at, 'y': y}]})
    frames(page)


def test_entry_view_and_drag(phone, base_url):
    open_room(phone, base_url, (390, 844), [])
    want = phone.evaluate("T.view()[0]")
    assert abs(want) > 1, '進房視角剛好是 0 就驗不出來'
    assert phone.evaluate(CAMERA) == pytest.approx([0, want, 0], abs=0.01), '進房視角沒有套用到鏡頭'
    deny = phone.locator('.a-dialog-deny-button')
    if deny.count():
        deny.click()
    drag(phone, 195, 500, 90)
    assert abs(phone.evaluate(CAMERA)[1] - want) > 10, '手指拖不動'
    assert phone.errors == []


def test_landscape_without_sensor_keeps_level(phone, base_url):
    open_room(phone, base_url, (390, 844), [])
    before = phone.evaluate(CAMERA)
    turn(phone, 844, 390, 90)
    assert phone.evaluate(CAMERA) == pytest.approx(before, abs=0.01), '沒有感應器資料，鏡頭不該轉走'
    turn(phone, 390, 844, 0)
    assert phone.evaluate(CAMERA) == pytest.approx(before, abs=0.01)


def test_sensor_still_moves_view(phone, base_url):
    """有真的感應器資料時，轉手機照樣能看四周。"""
    open_room(phone, base_url, (390, 844), [])
    send = """a => { window.dispatchEvent(new DeviceOrientationEvent('deviceorientation', { alpha: a, beta: 90, gamma: 0 })); }"""
    phone.evaluate(send, 40)
    frames(phone)
    before = phone.evaluate(CAMERA)
    phone.evaluate(send, 70)
    frames(phone)
    after = phone.evaluate(CAMERA)
    assert after[1] - before[1] == pytest.approx(30, abs=0.5) and after[0] == pytest.approx(0, abs=0.5)
