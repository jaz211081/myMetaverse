"""viewer 冒煙測試：載入、換房、上一頁／下一頁、GPU 資源不累積、門的名稱、隱藏標示。"""
from conftest import tour, two_way_pair, wait_node

HOTSPOTS = "[...document.querySelectorAll('#world .hotspot[data-kind=\"exit\"]')]"
# 每個出口標記後面緊接著它的名稱（cjk-label）
EXIT_LABELS = f"{HOTSPOTS}.map(m => ({{ value: m.nextElementSibling.getAttribute('cjk-label').value, visible: m.nextElementSibling.object3D.visible }}))"

MEMORY = "(() => { const m = document.querySelector('a-scene').renderer.info.memory; return [m.textures, m.geometries]; })()"


def click_exit(page, frm, to):
    """在 frm 點擊通往 to 的出口（出口標記的 data-index 就是 tour.json 裡的出口順序）。"""
    exits = tour()['nodes'][frm]['exits']
    idx = next((i for i, e in enumerate(exits) if e['to'] == to), -1)
    assert idx >= 0, f'{frm} 沒有通往 {to} 的出口'
    page.evaluate(f"document.querySelector('#world .hotspot[data-kind=\"exit\"][data-index=\"{idx}\"]').emit('click')")


def goto_node(page, base_url, node_id):
    page.goto(f'{base_url}?node={node_id}')
    wait_node(page, node_id)


def test_loads_start_node(page, base_url):
    t = tour()
    page.goto(base_url)
    wait_node(page, t['start'])
    assert f"node={t['start']}" in page.url and f"tour={t['id']}" in page.url
    labels = page.evaluate(EXIT_LABELS)
    expected = [t['nodes'][e['to']]['label'] for e in t['nodes'][t['start']].get('exits', [])]
    assert [l['value'] for l in labels] == expected
    assert page.errors == []


def test_exit_label_shows_on_hover(page, base_url):
    a, _ = two_way_pair()
    goto_node(page, base_url, a)
    assert not any(l['visible'] for l in page.evaluate(EXIT_LABELS)), '門的名稱平常應該隱藏'
    page.evaluate(f"{HOTSPOTS}[0].emit('mouseenter')")
    assert [l['visible'] for l in page.evaluate(EXIT_LABELS)][0] is True
    page.evaluate(f"{HOTSPOTS}[0].emit('mouseleave')")
    assert not any(l['visible'] for l in page.evaluate(EXIT_LABELS))


def test_hide_hotspots_toggle(page, base_url):
    a, _ = two_way_pair()
    goto_node(page, base_url, a)
    assert page.evaluate(f"{HOTSPOTS}.length") > 0
    page.keyboard.press('h')
    assert page.evaluate("document.querySelectorAll('#world .hotspot').length") == 0
    assert page.text_content('#hideBtn') == '顯示標示'
    # 隱藏中換房，新房間也不顯示
    page.click('#teleportBtn')
    page.click('#teleportPanel .tp-room:not(.here)')
    page.wait_for_function(f"document.documentElement.dataset.node !== {a!r}")
    page.wait_for_timeout(300)
    assert page.evaluate("document.querySelectorAll('#world .hotspot').length") == 0
    page.click('#hideBtn')
    assert page.evaluate("document.querySelectorAll('#world .hotspot').length") > 0
    assert page.text_content('#hideBtn') == '隱藏標示'
    assert page.errors == []


def test_legacy_room_param(page, base_url):
    t = tour()
    other = next(k for k in t['nodes'] if k != t['start'])
    page.goto(f'{base_url}?room={other}')
    wait_node(page, other)
    assert f'node={other}' in page.url and 'room=' not in page.url


def test_exit_and_history(page, base_url):
    a, b = two_way_pair()
    goto_node(page, base_url, a)
    click_exit(page, a, b)
    wait_node(page, b)
    page.go_back()
    wait_node(page, a)
    page.go_forward()
    wait_node(page, b)
    assert page.errors == []


def test_back_during_transition(page, base_url):
    a, b = two_way_pair()
    goto_node(page, base_url, a)
    click_exit(page, a, b)
    page.wait_for_timeout(150)   # 過場還沒結束就按上一頁
    page.go_back()
    page.wait_for_timeout(4000)
    wait_node(page, a)
    assert f'node={a}' in page.url


def test_gpu_memory_stable(page, base_url):
    a, b = two_way_pair()
    goto_node(page, base_url, a)
    page.wait_for_timeout(1500)  # 等背景換成高解析度
    seen = {a: [], b: []}
    for _ in range(3):
        click_exit(page, a, b); wait_node(page, b); page.wait_for_timeout(1500)
        seen[b].append(page.evaluate(MEMORY))
        click_exit(page, b, a); wait_node(page, a); page.wait_for_timeout(1500)
        seen[a].append(page.evaluate(MEMORY))
    for node, counts in seen.items():
        assert counts[-1] == counts[0], f'{node} 的 GPU 資源在來回換房後增加：{counts}'
