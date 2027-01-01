"""下載停住會中止並重抓、慢但有在前進的不會被誤殺、都失敗時說清楚並能按一下重試（site/js/core/download.js）。

用會故意卡住、慢慢給、中途斷線的伺服器。網頁裡「每秒數一下」改成每 50 毫秒，測試不用真的等幾十秒；秒數本身由 test_wait_seconds 看。
"""
import functools
import http.server
import re
import threading
import time

import pytest

from conftest import SITE, tour, wait_node
from test_space3d import EYE, FAR, HIGH, POS, SHOWN, SPACES, far_glb, frames, glb, make_door_tour, serve
from test_view_switch import BTN, open_at, ready_tour

FAST = "{ const every = setInterval, later = setTimeout; window.setInterval = (fn, ms, ...a) => every(fn, ms === 1000 ? 50 : ms, ...a); window.setTimeout = (fn, ms, ...a) => later(fn, [1000, 3000].includes(ms) ? 50 : ms, ...a); }"
ASK = "document.querySelector('#toast.ask')"
AGAIN = '#toast.ask button >> nth=0'


class Handler(http.server.SimpleHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def do_GET(self):
        name = self.path.split('?')[0].lstrip('/')
        if not name.startswith('bad/'):
            return super().do_GET()
        _, kind, *_ = name.split('/')
        asked = self.server.asked
        asked[name] = n = asked.get(name, 0) + 1
        data, good = b'x' * 4000, kind == 'good-once' or kind.endswith('once') and n > 1
        self.close_connection = True
        if kind == 'missing' or kind == 'broken':
            self.send_error(404 if kind == 'missing' else 503)
            return
        if kind.startswith('silent') and not good:             # 連上了但什麼都不回
            self.server.stop.wait(60)
            return
        self.send_response(200)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        try:
            if kind == 'slow':                                 # 每次給一點：共 2 秒，比中止的 0.4 秒長得多
                for i in range(20):
                    self.wfile.write(data[i * 200:(i + 1) * 200])
                    self.wfile.flush()
                    time.sleep(0.1)
            elif good:
                self.wfile.write(data)
            else:                                              # stuck：給一半就停；cut：給一半就斷線
                self.wfile.write(data[:2000])
                self.wfile.flush()
                if kind.startswith('stuck'):
                    self.server.stop.wait(60)
        except OSError:
            pass


@pytest.fixture(scope='module')
def rough():
    s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Handler, directory=str(SITE)))
    s.daemon_threads, s.asked, s.stop = True, {}, threading.Event()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    s.url = f'http://127.0.0.1:{s.server_address[1]}'
    yield s
    s.stop.set()
    s.shutdown()
    s.server_close()


@pytest.fixture
def lab(page, rough):
    """只有下載模組的空白頁。get(網址…) 回傳每個檔案的大小，或失敗的原因。"""
    page.add_init_script(FAST)
    page.goto(f'{rough.url}/tours/index.json')
    rough.asked.clear()
    page.get = lambda *urls: page.evaluate("""async urls => {
      const { download, onGiveUp } = await import('/js/core/download.js');
      window.gaveUp = 0; onGiveUp(() => window.gaveUp++);
      return Promise.all(urls.map(u => download(u).then(b => b.size, e => e.message)));
    }""", list(urls))
    page.asked = rough.asked
    return page


@pytest.mark.parametrize('kind', ['silent', 'stuck', 'cut'], ids=['完全不回應', '給一半停住', '給一半斷線'])
def test_retries_until_it_works(lab, kind):
    url = f'/bad/{kind}-once/a'
    assert lab.get(url) == [4000] and lab.asked[url[1:]] == 2 and lab.evaluate('window.gaveUp') == 0


@pytest.mark.parametrize('kind', ['silent', 'cut', 'broken'], ids=['完全不回應', '斷線', '伺服器忙'])
def test_gives_up_after_three_tries(lab, kind):
    url = f'/bad/{kind}/b'
    assert '試了 3 次' in lab.get(url)[0] and lab.asked[url[1:]] == 3 and lab.evaluate('window.gaveUp') == 1


def test_missing_file_is_not_retried(lab):
    assert '404' in lab.get('/bad/missing/c')[0] and lab.asked['bad/missing/c'] == 1 and lab.evaluate('window.gaveUp') == 0


def test_slow_but_moving_is_never_cut(lab):
    """慢的那個花的時間是中止期限的好幾倍；同時在等的另一個也不能算停住，等大家都安靜才開始數。"""
    t0 = time.time()
    sizes = lab.get('/bad/slow/d', '/bad/silent-once/d')
    assert sizes == [4000, 4000] and lab.asked == {'bad/slow/d': 1, 'bad/silent-once/d': 2}
    assert time.time() - t0 > 2


def test_wait_seconds():
    """都失敗要在「仍在載入」（30 秒）出現前有結果；一次至少等 8 秒，手機換基地台、短暫沒訊號才不會被當成停住。"""
    js = (SITE / 'js/core/download.js').read_text(encoding='utf-8')
    waits = [int(n) for n in re.search(r'QUIET_S = \[([\d, ]+)\]', js)[1].split(',')]
    pauses = [int(n) for n in re.search(r'PAUSE_MS = \[([\d, ]+)\]', js)[1].split(',')]
    assert min(waits) >= 8 and len(pauses) == len(waits) - 1 and sum(waits) + sum(pauses) / 1000 < 30


def test_short_disconnection_waits_for_the_network(lab):
    """裝置離線時 fetch 立刻失敗，三次一下就用完。要等網路回來再抓，不能馬上放棄。"""
    lab.evaluate("import('/js/core/download.js')")
    lab.context.set_offline(True)
    lab.evaluate("async () => { const { download } = await import('/js/core/download.js'); window.got = null; download('/bad/good-once/e').then(b => { window.got = b.size; }, e => { window.got = e.message; }); }")
    lab.wait_for_timeout(2000)
    assert lab.evaluate('window.got') is None, '還沒放棄'
    lab.context.set_offline(False)
    lab.wait_for_function('window.got !== null')
    assert lab.evaluate('window.got') == 4000


def hang(page, pattern):
    """這些檔案不回應。回傳要過的網址；page.unroute(pattern) 就恢復正常。"""
    held = []
    page.route(pattern, lambda r: held.append(r.request.url))
    return held


def test_switch_to_3d_fails_then_retry_works(page, base_url):
    page.add_init_script(FAST)
    t, a, *_ = ready_tour()
    del t['spaces']['test-a']['generator']
    room = glb([[[0, 0, 0], [6, 0, 0], [6, 0, -4], [0, 0, -4]]])
    page.route('**/spaces/test-a/*.glb', lambda r: r.fulfill(content_type='model/gltf-binary', body=room))
    held = hang(page, '**/spaces/test-a/shell.glb')
    open_at(page, base_url, t, a, view=None)
    page.click(BTN)
    page.wait_for_function(ASK)
    assert '載不進來' in page.inner_text('#toast') and '重試' in page.inner_text('#toast') and len(held) == 3
    assert not page.evaluate(SHOWN) and page.evaluate("!!document.querySelector('a-sky')"), '照片還在'
    page.unroute('**/spaces/test-a/shell.glb')
    page.click(AGAIN)
    page.wait_for_function("document.documentElement.dataset.view === '3d'")
    assert page.evaluate(SHOWN) and not page.evaluate(ASK)


def test_missing_piece_in_3d_says_so_and_retry_stays_in_place(page, base_url):
    """3D 裡有東西抓不到：照樣能走，訊息一直留著；網路沒好時按重試不會弄丟現在的畫面，好了就補上，人留在原地。"""
    page.add_init_script(FAST)
    t, a, *_ = make_door_tour(eye=(6.8, EYE, -0.3))
    t['spaces']['test-c'].update(simple=['test-d'])
    far_glb(page)
    held = hang(page, '**/far/*.glb')
    serve(page, t)
    page.goto(f'{base_url}?node={a}&view=3d{HIGH}')
    wait_node(page, a)
    page.wait_for_function(ASK)
    assert '沒有下載完' in page.inner_text('#toast') and len(held) == 3
    x = page.evaluate(POS)[0]
    page.keyboard.down('a')
    page.wait_for_function(f'{POS}[0] < {x - 0.3}')
    page.keyboard.up('a')
    frames(page, 5)
    here = page.evaluate(POS)
    page.click(AGAIN)                                          # 網路還沒好
    page.wait_for_function("document.querySelector('#toast').textContent.includes('重新下載中')")
    page.wait_for_function(ASK)
    assert len(held) == 6 and 'space:test-c' in page.evaluate(SPACES) and page.evaluate(SHOWN)
    page.unroute('**/far/*.glb')
    far_glb(page)
    page.click(AGAIN)
    page.wait_for_function(f"{FAR}.some(([k]) => k === 'far-test-d')")
    page.wait_for_function("!document.querySelector('#fade').classList.contains('on')")
    now = page.evaluate(POS)
    assert max(abs(p - q) for p, q in zip(here, now)) < 0.02 and not page.evaluate(ASK) and page.evaluate(SHOWN)


def test_room_change_fails_keeps_the_old_photo(page, base_url):
    page.add_init_script(FAST)
    nodes, a = tour()['nodes'], tour()['start']
    near = {nodes[a]['pano']} | {nodes[e['to']]['pano'] for e in nodes[a].get('exits', [])}
    b = next(k for k, n in nodes.items() if n['pano'] not in near)
    page.goto(f'{base_url}?node={a}')
    wait_node(page, a)
    hang(page, f"**/pano/{nodes[b]['pano']}@*")
    page.evaluate("async to => (await import('/js/core/events.js')).emit('navigate', { to, via: 'teleport' })", b)
    page.wait_for_function(ASK)
    assert page.evaluate("!!document.querySelector('a-sky').getObject3D('mesh').material.map"), '原本的照片還在'
    assert not page.evaluate("document.querySelector('#fade').classList.contains('on') || document.querySelector('#loader').classList.contains('on')")
    assert page.evaluate('document.documentElement.dataset.node') == a
    page.unroute(f"**/pano/{nodes[b]['pano']}@*")
    page.click(AGAIN)
    wait_node(page, b)


def test_furniture_does_not_vanish_when_walking_in(page, base_url):
    """隔壁的家具還沒到就走進去：真的外殼和簡化版一起畫，家具到了才拿掉簡化版。"""
    t, a, b, *_ = make_door_tour()
    t['spaces']['test-c'].update(sees=['test-d'], simple=['test-d'])
    far_glb(page)
    page.add_init_script("window.slow = new Promise(r => { window.letGo = r; }); window.addEventListener('DOMContentLoaded', () => import('/js/viewer/space3d/test-room.js').then(m => { m.testRoom.slow = window.slow; }))")
    serve(page, t)
    page.goto(f'{base_url}?node={a}&view=3d{HIGH}')
    wait_node(page, a)
    page.wait_for_function(f"{SPACES}.includes('space:test-d') && {FAR}.length === 1")
    page.evaluate("async to => (await import('/js/core/events.js')).emit('navigate', { to, via: 'teleport' })", b)
    wait_node(page, b)
    frames(page)
    real = "document.querySelector('a-scene').object3D.children.find(o => o.name === 'space:test-d').visible"
    assert page.evaluate(real) and page.evaluate(FAR) == [['far-test-d', True]]
    page.evaluate('window.letGo()')
    page.wait_for_function(f"{real} && !{FAR}[0][1]")


def test_first_room_gets_its_own_simple_version(page, base_url):
    """直接進到一間（從照片切過來、跳到不相鄰的房間）：自己的簡化版也抓，家具到齊前先頂著，到齊才拿掉。
    簡化版要讓在真的牆後面，兩層牆才不會閃；拿掉前後都不能再下載一次。"""
    t, a, b, *_ = make_door_tour()
    t['spaces']['test-c'].update(simple=['test-d'])
    far_glb(page)
    asked = []
    page.on('request', lambda r: asked.append(r.url) if '/far/' in r.url else None)
    page.add_init_script("window.slow = new Promise(r => { window.letGo = r; }); window.addEventListener('DOMContentLoaded', () => import('/js/viewer/space3d/test-room.js').then(m => { m.testRoom.slow = window.slow; }))")
    serve(page, t)
    page.goto(f'{base_url}?node={b}&view=3d{HIGH}')
    wait_node(page, b)
    page.wait_for_function(f"JSON.stringify({FAR}) === JSON.stringify([['far-test-d', true]])")
    frames(page)
    behind = """(() => { let v = null; const s = document.querySelector('a-scene'); s.object3D.children.find(o => o.name === 'far:far-test-d').traverse(o => {
      if (o.isMesh) v = s.renderer.properties.get(o.material).uniforms.behind.value; }); return v; })()"""
    assert page.evaluate(SHOWN) and page.evaluate(behind) > 0
    page.evaluate('window.letGo()')
    page.wait_for_function(f'!{FAR}[0][1]')
    assert page.evaluate(behind) == 0 and len(asked) == 1
