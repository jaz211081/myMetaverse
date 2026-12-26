"""左上角跳轉選單：每個 node 都到得了（走不到的房間靠它），到了沒有出口的 node 也出得來。

全部用滑鼠真的點按鈕與選單，並以天空球實際掛上的全景圖確認場景換了。
"""
import pytest

from conftest import tour, wait_node

# 這幾個 node 從起點走門到不了（或沒有出口），只能靠選單，所以點名檢查。
# node id 發佈後不改名；如果這裡失敗是因為刻意刪掉了某個 node，再改這份清單。
MENU_ONLY = ['laundry', 'room202', 'wc2', '1f_restroom']

SKY_SRC = """(() => {
  const mesh = document.querySelector('#world a-sky')?.getObject3D('mesh');
  return mesh?.material.map?.image?.src || '';
})()"""


def jump(page, node_id):
    """開選單、點 node_id 的按鈕，確認網址與天空球都換成它。"""
    page.click('#teleportBtn')
    page.click(f'#teleportPanel.open .tp-room[data-node="{node_id}"]', timeout=5000)
    wait_node(page, node_id)
    pano = tour()['nodes'][node_id]['pano']
    assert f'/{pano}@' in page.evaluate(SKY_SRC), f'{node_id} 的場景沒有換成 {pano}'
    assert f'node={node_id}' in page.url


def open_start(page, base_url):
    start = tour()['start']
    page.goto(base_url)
    wait_node(page, start)
    return start


def test_menu_reaches_every_node(page, base_url):
    start = open_start(page, base_url)
    nodes = tour()['nodes']
    page.click('#teleportBtn')
    listed = page.eval_on_selector_all('#teleportPanel .tp-room', 'bs => bs.map(b => b.dataset.node)')
    assert sorted(listed) == sorted(nodes)
    page.click('#teleportBtn')                    # 收起來
    for node_id in [n for n in nodes if n != start] + [start]:
        jump(page, node_id)
    assert page.errors == []


@pytest.mark.parametrize('viewport', [(1000, 600), (390, 844), (844, 390)], ids=['桌面', '手機直向', '手機橫向'])
def test_menu_only_rooms_in_and_out(page, base_url, viewport):
    page.set_viewport_size({'width': viewport[0], 'height': viewport[1]})
    start = open_start(page, base_url)
    missing = [n for n in MENU_ONLY if n not in tour()['nodes']]
    assert not missing, f'tour.json 裡沒有 {missing}'
    for node_id in MENU_ONLY:
        jump(page, node_id)
    # 停在沒有出口的 1f_restroom：畫面上沒有門，仍能用選單離開
    assert page.evaluate("document.querySelectorAll('#world .hotspot[data-kind=\"exit\"]').length") == 0
    jump(page, start)
    assert page.errors == []
