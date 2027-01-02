"""只使用內建的烘焙假房間、拉門和程式產生的遠景。"""
import pytest
from conftest import wait_node
from test_sky import SCENE
from test_space3d import BRIGHTNESS, FAR, HIGH, door_ready, enter, far_glb, frames, make_door_tour, make_tour, no_errors


def pair(pitch=-20):
    t, a, b, *_ = make_door_tour(pitch=pitch)
    t['spaces']['test-c'].update(sees=['test-d'], far=['far-street'], viewLight={'test-d': 4.5}, skyFrom='test-d')
    t['spaces']['test-d'].update(sees=['test-c'], far=['far-street'], viewLight={'test-c': .35})
    return t, a, b


def ready(page, base_url, pitch=-20):
    t, a, b = pair(pitch)
    far_glb(page)
    enter(page, base_url, t, a, extra=HIGH)
    door_ready(page)
    page.wait_for_function(f"{FAR}.length === 1")
    frames(page)
    return a, b


OUTSIDE = """(() => {
  const s = document.querySelector('a-scene').object3D;
  return [s.getObjectByName('window-sky').material.uniforms.skyGain?.value,
          s.getObjectByName('far:far-street').children[0].material.color.r];
})()"""


def test_walk_exposure(page, base_url):
    # 往下看 25 度：畫進畫面的東西才讀得到亮度。眼高 1.60 公尺時，20 度看不到自己這間假房間的地板（剛好在畫面下緣外面），讀不到值
    a, b = ready(page, base_url, pitch=-25)
    light = page.evaluate(BRIGHTNESS)
    unseen = [k for k in ('test-c', 'test-d') if light.get(k) == []]
    assert light == {'test-c': [1], 'test-d': [4.5]}, f'{unseen} 沒有東西畫進畫面，讀不到亮度，先看視角和眼高' if unseen else light
    assert page.evaluate(OUTSIDE) == pytest.approx([4.5, 4.5])
    page.evaluate(f"""() => {{
      window.samples = [];
      function record() {{
        window.samples.push({BRIGHTNESS}['test-d'][0]);
        if (window.samples.length < 600) requestAnimationFrame(record);
      }}
      record();
    }}""")
    for key, node, target in [('w', b, 1), ('s', a, 4.5)]:
        page.keyboard.down(key)
        wait_node(page, node)
        page.keyboard.up(key)
        page.wait_for_function(f"{BRIGHTNESS}['test-d'][0] === {target}")
        if node == b:
            assert page.evaluate(BRIGHTNESS)['test-c'] == [.35]
            assert page.evaluate(OUTSIDE) == pytest.approx([1, 1])
    samples = page.evaluate('window.samples')
    assert all(1 <= v <= 4.5 for v in samples)
    assert sum(1 < v < 4.5 for v in samples) >= 6
    print('門檻取樣', len(samples), '最大相鄰比', max(max(x/y, y/x) for x, y in zip(samples, samples[1:])))
    no_errors(page)


def test_phone_exposure(browser, base_url):
    context = browser.new_context(viewport={'width': 390, 'height': 844}, has_touch=True, is_mobile=True)
    try:
        phone = context.new_page()
        ready(phone, base_url)
        assert phone.evaluate(BRIGHTNESS)['test-d'] == [4.5]
        assert phone.evaluate(OUTSIDE) == pytest.approx([4.5, 4.5])
    finally:
        context.close()


def test_plain_room(page, base_url):
    t, a, *_ = make_tour()
    t['spaces']['test-a'].update(sees=['test-b'], viewLight={'test-b': .23})
    enter(page, base_url, t, a)
    page.wait_for_function(f"{BRIGHTNESS}['test-b']?.[0] === .23")
    no_errors(page)


def test_linear_light_and_mirror(page, base_url):
    page.route('**/exposure-test', lambda r: r.fulfill(content_type='text/html', body='<!doctype html>'))
    page.goto(base_url + 'exposure-test')
    rows = [page.evaluate(SCENE, dict(gain=value)) for value in (.35, 1, 4.5)]
    assert len({row['calls'] for row in rows}) == 1
    for key in ('sun', 'direct', 'bounce', 'reflected'):
        a, b, c = [sum(row['colors'][key]) for row in rows]
        assert a < b < c
    for row in rows:
        colors = row['colors']
        print(row['calls'], colors['sun'], colors['reflected'], colors['direct'], colors['bounce'])
        for direct, mirror in [('sun', 'reflected'), ('direct', 'bounce')]:
            assert max(abs(a-b) for a,b in zip(colors[direct], colors[mirror])) < 10
    no_errors(page)


def test_threshold_and_reverse(page, base_url):
    page.goto(base_url + 'tours/index.json')
    state = page.evaluate("""async () => {
      const { createViewLight } = await import('/js/viewer/space3d/view-light.js');
      const e = createViewLight({a:{viewLight:{b:4.5,c:.35}, skyFrom:'b'}, b:{}, c:{}, d:{}});
      e.enter('a');
      const values = () => [e.room('a'), e.room('b'), e.room('c'), e.sky()];
      const tick = (id, count) => { for (let i=0;i<count;i++) e.update(id, 1/60); return values(); };
      for (let i=0; i<90; i++) tick(i%2?'a':'b', 1);
      return [values(), tick('b', 14), tick('a', 1), tick('a', 45), tick('d', 45)];
    }""")
    assert state[0] == state[3] == [1, 4.5, .35, 4.5]
    assert 1 < state[1][1] < 4.5 and abs(state[1][1] - state[2][1]) < .4
    assert state[4] == [1, 1, 1, 1]


def test_colour_gain(page, base_url):
    t, a, *_ = make_tour()
    t['spaces']['test-a'].update(sees=['test-b'], viewLight={'test-b': [.3, .31, .48]})
    enter(page, base_url, t, a)
    page.wait_for_function(f"{BRIGHTNESS}['test-b']?.[0] === .48")
    got = page.evaluate("""async () => {
      const scene = document.querySelector('a-scene'), r = scene.renderer, out = [];
      for (const id of ['test-a', 'test-b']) scene.object3D.getObjectByName('space:' + id).traverse(o => {
        const u = o.material && r.properties.get(o.material).uniforms;
        if (u?.spaceTint) out.push([id, u.spaceLight.value, [...u.spaceTint.value]]);
      });
      const { createViewLight } = await import('/js/viewer/space3d/view-light.js');
      const e = createViewLight({a: {viewLight: {b: [.3, .31, .48]}}, b: {}}), seen = [];
      e.enter('a');
      const rgb = () => e.tint('b').map(c => c * e.room('b'));
      seen.push(rgb());
      for (let i = 0; i < 90; i++) { e.update('b', 1/60); seen.push(rgb()); }
      return { out, seen };
    }""")
    b = [row for row in got['out'] if row[0] == 'test-b']
    assert b and all(row[2] == pytest.approx([.625, .6458, 1], abs=.001) for row in b)
    seen = got['seen']
    assert seen[0] == pytest.approx([.3, .31, .48]) and seen[-1] == [1, 1, 1]
    for channel in zip(*seen):
        assert all(y >= x - 1e-9 for x, y in zip(channel, channel[1:]))   # 三個顏色各自平順變亮，不來回
    no_errors(page)


def test_slow_fade_is_per_space(page, base_url):
    page.goto(base_url + 'tours/index.json')
    rows = page.evaluate("""async () => {
      const { createViewLight } = await import('/js/viewer/space3d/view-light.js');
      const spaces = {a:{viewLight:{b:8}, viewFade:.9}, b:{}, c:{viewLight:{b:4.5}}}, out = {};
      for (const [from, to] of ['ab', 'ba', 'cb', 'bc']) {
        const e = createViewLight(spaces);
        e.enter(from);
        let last = e.room('b'), end = 0, step = 1;
        for (let n = 1; n <= 120; n++) {
          e.update(to, 1/60);
          const v = e.room('b');
          if (v !== last) end = n;
          step = Math.max(step, v / last, last / v);
          last = v;
        }
        out[from + to] = [end / 60, last, step];
      }
      return out;
    }""")
    for key, seconds, last in [('ab', .9, 1), ('ba', .9, 8), ('cb', .45, 1), ('bc', .45, 4.5)]:
        assert rows[key][0] == pytest.approx(.08 + seconds, abs=.04) and rows[key][1] == last, (key, rows)
    assert rows['ab'][2] < rows['cb'][2]   # 8 倍拉長後，每格的變化比 4.5 倍還小


def test_stand_ins_and_shared_sky(page, base_url):
    t, a, *_ = make_door_tour(eye=(6.8, 1.55, -.3))
    t['spaces']['test-c'].update(simple=['test-d'], far=['far-street'], viewLight={'test-d': .35})
    far_glb(page)
    enter(page, base_url, t, a, extra=HIGH)
    page.wait_for_function(f"{FAR}.length === 2")
    frames(page)
    result = page.evaluate("""async () => {
      const T = await import('three'), s = document.querySelector('a-scene').object3D;
      const fill = new T.Color(0x5a5145).r;
      return [s.getObjectByName('far:far-test-d').children[0].material.color.r,
              s.getObjectByName('backdrop_test-d').material.color.r / fill,
              s.getObjectByName('backdrop_far-street').material.color.r / fill];
    }""")
    assert result == pytest.approx([.35, .35, 1])
    assert page.evaluate(OUTSIDE) == pytest.approx([1, 1])
    no_errors(page)


def test_view_light_data(page, base_url):
    t, *_ = pair()
    page.goto(base_url + 'tours/index.json')
    r = page.evaluate("""async t => {
      const {validateTour} = await import('/js/core/validate.js');
      const {serializeTour} = await import('/js/core/tour.js');
      const room = t.spaces['test-c'];
      const check = () => validateTour(t).errors.filter(x => /viewLight|skyFrom/.test(x));
      const keys = Object.keys(JSON.parse(serializeTour(t)).spaces['test-c']);
      return [keys.slice(-2), check(), ...[0, -1, '2', null].map(g => {
        room.viewLight['test-d'] = g;
        return check().length;
      })];
    }""", t)
    assert r == [['viewLight', 'skyFrom'], [], 1, 1, 1, 1]
