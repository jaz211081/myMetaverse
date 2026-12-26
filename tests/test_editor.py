"""編輯模式（?edit=1）：點選、放置、微調、復原、草稿、匯出。"""
import json

from conftest import tour, two_way_pair, wait_node

SEL_POS = '#editorPanel .ed-item.sel .ed-num'


def open_editor(page, base_url, node=None):
    """開編輯模式，停在一個有出口的 node，回傳它的 id。"""
    node = node or two_way_pair()[0]
    page.set_viewport_size({'width': 1280, 'height': 720})
    page.goto(f'{base_url}?edit=1&node={node}')
    wait_node(page, node)
    page.wait_for_selector('#editorPanel .ed-sec')
    return node


def view_text(page):
    """目前視角的讀數，如「90° / 0°」。"""
    return page.inner_text('#editorPanel .ed-view').split('：')[-1]  # 「目前視角…：90° / 0°」


def test_hotspot_click_selects_instead_of_navigating(page, base_url):
    node = open_editor(page, base_url)
    # data-node 只表示換房流程走完，不保證畫面已經繪製：相機矩陣要到下一次 render 才會套用進房視角。
    # 進房 yaw 不是 90°（世界正前方）時，太早投影會算出錯的螢幕座標，所以先等真的畫了新的一幀。
    frame = page.evaluate("document.querySelector('a-scene').renderer.info.render.frame")
    page.wait_for_function(f"document.querySelector('a-scene').renderer.info.render.frame >= {frame} + 2")
    # 算出第一個門在螢幕上的位置，點它
    x, y = page.evaluate("""(() => {
      const door = document.querySelector('#world .hotspot[data-kind="exit"][data-index="0"]');
      const v = door.object3D.getWorldPosition(new THREE.Vector3()).project(document.querySelector('a-scene').camera);
      const r = document.querySelector('a-scene').canvas.getBoundingClientRect();
      return [r.left + (v.x + 1) / 2 * r.width, r.top + (1 - v.y) / 2 * r.height];
    })()""")
    page.mouse.click(x, y)
    page.wait_for_timeout(1500)
    assert page.evaluate("document.documentElement.dataset.node") == node   # 沒有換房
    assert page.get_attribute('#editorPanel [data-exit="0"]', 'class').endswith('sel')
    assert page.errors == []


def test_place_nudge_undo(page, base_url):
    open_editor(page, base_url)
    page.click('#editorPanel [data-exit="0"]')
    original = page.inner_text(SEL_POS)
    page.click('#edPlace')
    page.mouse.click(640, 360)                     # 畫面中央 = 目前視角
    page.wait_for_timeout(300)
    assert page.inner_text(SEL_POS) == view_text(page)
    assert '未儲存' in page.inner_text('#editorPanel .ed-head')

    page.keyboard.press('Control+z')
    assert page.inner_text(SEL_POS) == original

    yaw0 = float(original.split('°')[0])
    page.keyboard.press('ArrowRight')
    page.keyboard.press('ArrowRight')
    assert page.inner_text(SEL_POS).startswith(f'{yaw0 + 2:g}°')
    page.keyboard.press('Control+z')               # 連續微調只記一筆復原
    assert page.inner_text(SEL_POS) == original
    assert page.errors == []


def test_download_is_canonical_and_draft_restores(page, base_url):
    node = open_editor(page, base_url)
    page.fill('#editorPanel .ed-field input[type=text]', '一樓大廳（改）')
    page.keyboard.press('Enter')
    with page.expect_download() as dl:
        page.click('text=⬇ 下載')
    text = open(dl.value.path(), encoding='utf-8').read()
    data = json.loads(text)
    assert data['nodes'][node]['label'] == '一樓大廳（改）'
    assert text.startswith('{\n  "schemaVersion": 1,')

    # 沒儲存就重新整理：會詢問是否恢復草稿
    page.once('dialog', lambda d: d.accept())
    page.reload()
    wait_node(page, node)
    page.wait_for_selector('#editorPanel .ed-sec')
    assert page.input_value('#editorPanel .ed-field input[type=text]') == '一樓大廳（改）'


def test_add_node_with_chinese_name(page, base_url):
    node = open_editor(page, base_url)
    nodes = tour()['nodes']
    floor = nodes[node]['floor']
    new_id = next(f'{floor}-{i}' for i in range(1, 999) if f'{floor}-{i}' not in nodes)   # 樓層-編號，自動產生
    page.once('dialog', lambda d: d.accept('後陽台'))
    page.click('text=＋ 新增 node')
    wait_node(page, new_id)
    page.wait_for_selector('#editorPanel .ed-sec')
    assert page.input_value('#editorPanel .ed-field input[type=text]') == '後陽台'
    assert f'node={new_id}' in page.url
    # 原本的 node 多了一個通往新 node 的出口，新 node 有一個回去的出口
    with page.expect_download() as dl:
        page.click('text=⬇ 下載')
    data = json.loads(open(dl.value.path(), encoding='utf-8').read())
    assert data['nodes'][new_id]['label'] == '後陽台'
    assert any(e['to'] == new_id for e in data['nodes'][node]['exits'])
    assert data['nodes'][new_id]['exits'][0]['to'] == node
    assert page.errors == []
