"""只使用程式建立的布、窗紗與房間。"""
import json
import struct
from pathlib import Path

import pytest
from edit_server import encode, quad_image
from test_space3d import POS, enter, frames, glb, make_tour, navigate, rest

SCENE = Path(__file__).with_name('near_fade.js').read_text(encoding='utf8')


def render(page, base_url, tagged=True, bench=False, blend=False):
    index = Path(__file__).parents[1].joinpath('site/index.html').read_text(encoding='utf8')
    head = index.split('<script type="importmap">')[1].split('</script>')[0]
    page.route('**/fade-test', lambda r: r.fulfill(content_type='text/html', body=f'<script type="importmap">{head}</script>'))
    page.goto(base_url + 'fade-test')
    result = page.evaluate(SCENE, dict(tagged=tagged, bench=bench, blend=blend))
    assert not page.errors, page.errors
    return result


def test_hanging_cloth(page, base_url):
    data = render(page, base_url)
    assert data['close']['red'] == 0 and data['close']['glass'] == 1, data
    assert data['inside']['red'] == data['behind']['red'] == 0
    assert data['far']['red'] == data['restored']['red'] == data['leaving']['red'] == 1
    assert data['half']['red'] == pytest.approx(.5, abs=.02)
    assert data['half']['glass'] + data['half']['red'] == 1
    assert data['turned']['red'] == 0 and data['back']['hash'] == data['half']['hash']
    assert min(data['edge']) > .999
    assert data['mirror']['red'] == data['other']['red'] == 1
    assert data['separated'] and data['depth'] and not data['transparent']
    assert data['hit'] and data['close']['calls'] == data['far']['calls']
    assert data['eyes'] == pytest.approx([.5, .5])
    print('dither', data['half'])


def test_empty_webgl_context(page):
    """只建立 WebGL2，不編譯任何著色器。讓瀏覽器處理跨格的上下文遺失事件。"""
    assert page.evaluate("""async () => {
        const gl = document.createElement('canvas').getContext('webgl2');
        const ext = gl.getExtension('WEBGL_debug_renderer_info');
        const driver = ext && gl.getParameter(ext.UNMASKED_RENDERER_WEBGL);
        for (let i = 0; i < 3; i++) await new Promise(requestAnimationFrame);
        return [gl.isContextLost(), gl.getError(), !!driver && driver.includes('SwiftShader')];
    }""") == [False, 0, True]


def test_blend_control(page, base_url):
    blended = render(page, base_url, tagged=False, blend=True)
    print('blend', blended)
    assert blended['mean'] > .80


def test_unmarked_cloth(page, base_url):
    requests = []
    page.on('request', lambda r: requests.append(r.url))
    data = render(page, base_url, tagged=False)
    assert not any(url.endswith('/near-fade.js') for url in requests)
    assert data['close']['red'] == data['half']['red'] == 1
    assert not data['separated']


def marked_glb():
    data = glb([[[1.7, 0, -3], [1.7, 0, -1], [1.7, 2.6, -1], [1.7, 2.6, -3]]])
    length = struct.unpack_from('<I', data, 12)[0]
    doc = json.loads(data[20:20 + length])
    doc['nodes'][0].update(name='test_cloth', extras={'nearFade': True})
    text = json.dumps(doc).encode()
    text += b' ' * (-len(text) % 4)
    return data[:8] + struct.pack('<II', len(data) + len(text) - length, len(text)) + data[16:20] + text + data[20 + length:]


def test_glb_walk_switch_and_vr(page, base_url):
    t, a, b, _, pano = make_tour()
    fake = encode(quad_image(64, 32), 'WEBP')
    page.route('**/pano/**', lambda r: r.fulfill(content_type='image/webp', body=fake))
    del t['spaces']['test-a']['generator']
    floor = [[0, 0, 0], [6, 0, 0], [6, 0, -4], [0, 0, -4]]
    wall = [[3, 0, 0], [3, 2.6, 0], [3, 2.6, -4], [3, 0, -4]]
    page.route('**/spaces/test-a/*.glb', lambda r: r.fulfill(content_type='model/gltf-binary',
               body=marked_glb() if r.request.url.endswith('props.glb') else glb([floor, wall])))
    page.set_viewport_size({'width': 390, 'height': 844})
    enter(page, base_url, t, a)
    check = """() => {
        const scene = document.querySelector('a-scene'), cloth = scene.object3D.getObjectByName('test_cloth');
        return cloth && scene.renderer.properties.get(cloth.material).uniforms?.nearCoverage?.value === 0;
    }"""
    page.wait_for_function(check)
    page.evaluate("document.querySelector('a-scene').addState('vr-mode')")
    frames(page)
    assert page.evaluate(check)
    page.evaluate("document.querySelector('a-scene').removeState('vr-mode')")
    page.keyboard.down('w')
    page.wait_for_function(f'{POS}[0] > 2')
    x, *_ = rest(page)
    page.keyboard.up('w')
    assert x == pytest.approx(2.78, abs=.03)
    navigate(page, b)
    navigate(page, pano)
    assert page.evaluate("!!document.querySelector('a-sky')")
    navigate(page, a)
    page.wait_for_function(check)
    assert not page.errors
