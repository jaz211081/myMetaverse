"""編輯模式（?edit=1）：點選、放置、微調、復原、草稿、匯出。"""
import json

from conftest import wait_node

SEL_POS = '#editorPanel .ed-item.sel .ed-num'


def open_editor(page, base_url, node='hall1'):
    page.set_viewport_size({'width': 1280, 'height': 720})
    page.goto(f'{base_url}?edit=1&node={node}')
    wait_node(page, node)
    page.wait_for_selector('#editorPanel .ed-sec')


def view_yaw(page):
    text = page.inner_text('#editorPanel .ed-view')  # 「目前視角…：90° / 0°」
    return float(text.split('：')[-1].split('°')[0])


def test_hotspot_click_selects_instead_of_navigating(page, base_url):
    open_editor(page, base_url)
    # 算出第一個門在螢幕上的位置，點它
    x, y = page.evaluate("""(() => {
      const door = document.querySelector('#world .hotspot[data-kind="exit"][data-index="0"]');
      const v = door.object3D.getWorldPosition(new THREE.Vector3()).project(document.querySelector('a-scene').camera);
      const r = document.querySelector('a-scene').canvas.getBoundingClientRect();
      return [r.left + (v.x + 1) / 2 * r.width, r.top + (1 - v.y) / 2 * r.height];
    })()""")
    page.mouse.click(x, y)
    page.wait_for_timeout(1500)
    assert page.evaluate("document.documentElement.dataset.node") == 'hall1'   # 沒有換房
    assert page.get_attribute('#editorPanel [data-exit="0"]', 'class').endswith('sel')
    assert page.errors == []


def test_place_nudge_undo(page, base_url):
    open_editor(page, base_url)
    page.click('#editorPanel [data-exit="0"]')
    original = page.inner_text(SEL_POS)
    page.click('#edPlace')
    page.mouse.click(640, 360)                     # 畫面中央 = 目前視角
    page.wait_for_timeout(300)
    assert page.inner_text(SEL_POS) == f'{view_yaw(page):g}° / 0°'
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
    open_editor(page, base_url)
    page.fill('#editorPanel .ed-field input[type=text]', '一樓大廳（改）')
    page.keyboard.press('Enter')
    with page.expect_download() as dl:
        page.click('text=⬇ 下載')
    text = open(dl.value.path(), encoding='utf-8').read()
    data = json.loads(text)
    assert data['nodes']['hall1']['label'] == '一樓大廳（改）'
    assert text.startswith('{\n  "schemaVersion": 1,')

    # 沒儲存就重新整理：會詢問是否恢復草稿
    page.once('dialog', lambda d: d.accept())
    page.reload()
    wait_node(page, 'hall1')
    page.wait_for_selector('#editorPanel .ed-sec')
    assert page.input_value('#editorPanel .ed-field input[type=text]') == '一樓大廳（改）'
