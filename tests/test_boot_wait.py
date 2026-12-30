"""故障注入首頁環景。圖片全由程式產生，依 html 狀態判定進房，不等一次性事件。"""
import io

import pytest
from PIL import Image

from conftest import tour, wait_node


@pytest.fixture
def home(page, base_url):
    data = io.BytesIO()
    Image.new('RGB', (64, 32), (32, 64, 96)).save(data, format='WEBP')
    page.route('**/pano/**', lambda r: r.fulfill(body=data.getvalue(), content_type='image/webp'))
    page.set_viewport_size({'width': 320, 'height': 200})
    # 手動觸發開頁與解碼的期限。保留 clearTimeout 的語意。
    page.add_init_script("""{
      const later = window.setTimeout, cancel = window.clearTimeout, alarms = new Map();
      window.setTimeout = (fn, ms, ...args) => {
        if (![8000, 30000].includes(ms)) return later(fn, ms, ...args);
        const id = later(fn, 120000, ...args);
        alarms.set(id, {fn, ms});
        return id;
      };
      window.clearTimeout = id => { alarms.delete(id); cancel(id); };
      window.ring = ms => {
        for (const [id, alarm] of [...alarms]) if (alarm.ms === ms) {
          clearTimeout(id);
          alarm.fn();
        }
      };
    }""")
    return base_url


def stalled(page):
    assert not page.evaluate('document.documentElement.dataset.node')
    page.evaluate('ring(30000)')
    assert page.is_visible('#loadSlow')
    assert '仍在載入' in page.inner_text('#loadSlow')


@pytest.mark.parametrize('pattern', ['**/main.js', '**/aframe-v*.js', '**/js/ui/info.js',
                                     '**/tours/index.json', '**/tour.json', '**/pano/*@2k.webp'])
def test_download_stall(page, home, pattern):
    pending = []
    page.route(pattern, lambda r: pending.append(r))
    with page.expect_request(pattern):
        page.goto(home, wait_until='commit')
    page.wait_for_function("document.getElementById('loadError')", polling=50)
    page.wait_for_timeout(250)
    stalled(page)
    assert len(pending) == 1
    pending[0].abort()
    if pattern == '**/main.js':
        page.wait_for_selector('#loadError', state='visible')
        assert page.is_hidden('#loadSlow')


def test_reload_after_stall(page, home):
    pending = []
    page.route('**/tour.json', lambda r: pending.append(r))
    with page.expect_request('**/tour.json'):
        page.goto(home)
    stalled(page)
    page.unroute('**/tour.json')
    page.click('#loadSlow button')
    wait_node(page, tour()['start'])
    assert page.is_hidden('#loadSlow') and not page.errors


def test_stylesheet_delays_scripts(page, home):
    held = []
    page.route('**/css/main.css', lambda r: held.append(r))
    with page.expect_request('**/css/main.css'):
        page.goto(home, wait_until='commit')
    page.wait_for_function("document.getElementById('loadError')", polling=50)
    page.evaluate('ring(30000)')
    # 樣式表可能擋住首次繪製，只能驗證 DOM。
    assert page.evaluate("!document.getElementById('loadSlow').hidden")
    assert not page.evaluate('document.documentElement.dataset.node')
    held[0].continue_()
    wait_node(page, tour()['start'])
    assert page.is_hidden('#loadSlow')


def test_early_scene_and_late_success(page, home):
    held = []
    page.route('**/tours/index.json', lambda r: held.append(r))
    with page.expect_request('**/tours/index.json'):
        page.goto(home)
    page.wait_for_function("document.querySelector('a-scene').hasLoaded")
    stalled(page)
    page.evaluate("""() => {
      Object.defineProperty(document.fonts, 'ready', {value: new Promise(() => {})});
      window.requestAnimationFrame = () => 0;
    }""")
    held[0].continue_()
    page.wait_for_function('document.documentElement.dataset.node', polling=50)
    wait_node(page, tour()['start'])
    assert page.is_hidden('#loadSlow') and not page.errors


def test_scene_event_never_arrives(page, home):
    page.route('**/js/main.js', lambda r: r.fulfill(content_type='text/javascript', body="""
        const scene = document.querySelector('a-scene');
        Object.defineProperty(scene, 'hasLoaded', {get: () => false, set: () => {}});
        const listen = scene.addEventListener.bind(scene);
        scene.addEventListener = (type, ...args) => {
          if (type === 'loaded') { window.waiting = true; return; }
          return listen(type, ...args);
        };
    """ + r.fetch().text()))
    page.goto(home)
    page.wait_for_function('window.waiting', polling=50)
    stalled(page)


@pytest.mark.parametrize('fault', ['silent', 'throw', 'reject'])
def test_decode(page, home, fault):
    page.add_init_script("""{
      HTMLImageElement.prototype.decode = function () {
        window.decoding = true;
        if ('FAULT' === 'throw') throw Error('wrapper');
        if ('FAULT' === 'reject') return Promise.reject(Error('decode'));
        return new Promise(() => {});
      };
    }""".replace('FAULT', fault))
    page.goto(home)
    page.wait_for_function('window.decoding', polling=50)
    if fault == 'silent':
        assert not page.evaluate('document.documentElement.dataset.node')
        page.evaluate('ring(8000)')
    wait_node(page, tour()['start'], timeout=5000)
    assert page.evaluate("document.querySelector('a-sky').getObject3D('mesh').material.map.image.naturalWidth") == 64
    assert page.is_hidden('#loadSlow') and not page.errors


def test_background_download(page, home):
    held = []
    page.route('**/pano/*@4k.webp', lambda r: held.append(r))
    page.add_init_script("Object.defineProperty(navigator, 'deviceMemory', {value: 8})")
    with page.expect_request('**/pano/*@4k.webp'):
        page.goto(home, wait_until='commit')
    wait_node(page, tour()['start'])
    page.evaluate('ring(30000)')
    assert page.is_hidden('#loadSlow')
    for r in held:
        r.abort()


def test_paused_frames_before_boot(page, home):
    page.add_init_script('window.requestAnimationFrame = () => 0')
    page.goto(home)
    page.wait_for_function('document.documentElement.dataset.node', polling=50, timeout=5000)
    assert page.evaluate('document.documentElement.dataset.node') == tour()['start']


def test_tour_mismatch_is_detectable(page, home):
    data = tour()
    expected = data['start']
    data['start'] = next(k for k in data['nodes'] if k != expected)
    page.route('**/tour.json', lambda r: r.fulfill(json=data))
    page.goto(home)
    wait_node(page, data['start'])
    assert page.evaluate('document.documentElement.dataset.node') != expected
    assert page.is_hidden('#loadSlow')


@pytest.mark.parametrize('end', ['arrive', 'fail'])
def test_room_change_stall(page, home, end):
    """換房時下載沒有回應：30 秒後提示可以重新載入。後來載到了或失敗了，提示都要收起來。"""
    nodes, a = tour()['nodes'], tour()['start']
    near = {nodes[a]['pano']} | {nodes[e['to']]['pano'] for e in nodes[a].get('exits', [])}     # 隔壁的圖已經預載，不會再下載
    b = next(k for k, n in nodes.items() if n['pano'] not in near)
    page.goto(f'{home}?node={a}')
    wait_node(page, a)
    held = []
    page.route('**/pano/*@2k.webp', lambda r: held.append(r))
    page.evaluate("async to => (await import('/js/core/events.js')).emit('navigate', { to, via: 'teleport' })", b)
    page.wait_for_function("document.querySelector('#loader.on')", polling=50)
    page.wait_for_timeout(250)
    page.evaluate('ring(30000)')
    assert page.is_visible('#loadSlow')
    # 先回應扣住的，再放掉攔截（反過來 Playwright 會說已經處理過）
    page.route('**/pano/**', lambda r: r.abort() if end == 'fail' else r.fallback())
    for r in held:
        r.abort() if end == 'fail' else r.continue_()
    if end == 'arrive':
        wait_node(page, b)
    else:
        page.wait_for_function("document.getElementById('loadSlow').hidden", polling=50)
        assert page.evaluate('document.documentElement.dataset.node') == a
    assert page.is_hidden('#loadSlow')
