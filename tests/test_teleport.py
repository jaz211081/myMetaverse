"""左上角跳轉選單：每個 node 都到得了（走不到的房間靠它），到了沒有出口的 node 也出得來。

全部用滑鼠真的點按鈕與選單，並以天空球實際掛上的全景圖確認場景換了。
"""
import pytest

from conftest import tour, wait_node

# 這幾個 node 以前從起點走門到不了（或沒有出口），點名檢查選單能進也能出。
# 走門的連通性由 test_tour_data.py 的 test_every_node_walkable 檢查。
# node id 發佈後不改名；如果這裡失敗是因為刻意刪掉了某個 node，再改這份清單。
MENU_ONLY = ['laundry', '1f_restroom']

# 全景圖由 core/download.js 下載後用 blob 網址顯示，網址看不出是哪一張，所以比像素：
# 天空球上的圖和那個 node 的全景圖檔（2k 或 4k）縮成同樣大小，回傳每個顏色值最大的差距
SKY_DIFF = """async pano => {
  const img = document.querySelector('#world a-sky')?.getObject3D('mesh')?.material.map?.image;
  if (!img?.naturalWidth) return 255;
  const small = image => {
    const c = Object.assign(document.createElement('canvas'), { width: 128, height: 64 }).getContext('2d');
    c.drawImage(image, 0, 0, 128, 64);
    return c.getImageData(0, 0, 128, 64).data;
  };
  const file = new Image();
  file.src = `tours/${new URLSearchParams(location.search).get('tour')}/pano/${pano}@${img.naturalWidth === 4096 ? '4k' : '2k'}.webp`;
  await file.decode();
  const a = small(img), b = small(file);
  return a.reduce((most, v, i) => Math.max(most, Math.abs(v - b[i])), 0);
}"""


def jump(page, node_id):
    """開選單、點 node_id 的按鈕，確認網址與天空球都換成它。"""
    page.click('#teleportBtn')
    page.click(f'#teleportPanel.open .tp-room[data-node="{node_id}"]', timeout=5000)
    wait_node(page, node_id)
    pano = tour()['nodes'][node_id]['pano']
    assert page.evaluate(SKY_DIFF, pano) <= 2, f'{node_id} 的場景沒有換成 {pano}'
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
    jump(page, start)
    assert page.errors == []
