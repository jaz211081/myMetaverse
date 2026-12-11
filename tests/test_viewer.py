"""viewer 冒煙測試：載入、換房、上一頁／下一頁、GPU 資源不累積、門的名稱、隱藏標示。"""
from conftest import wait_node

HOTSPOTS = "[...document.querySelectorAll('#world .hotspot[data-kind=\"exit\"]')]"
# 每個出口標記後面緊接著它的名稱（cjk-label）
EXIT_LABELS = f"{HOTSPOTS}.map(m => ({{ value: m.nextElementSibling.getAttribute('cjk-label').value, visible: m.nextElementSibling.object3D.visible }}))"

MEMORY = "(() => { const m = document.querySelector('a-scene').renderer.info.memory; return [m.textures, m.geometries]; })()"


def click_exit(page, to):
    """點擊通往 to 的出口（依 tour.json 的出口順序找到對應的門）。"""
    idx = page.evaluate(f"""(async () => {{
      const q = new URLSearchParams(location.search);
      const t = await (await fetch(`tours/${{q.get('tour')}}/tour.json`)).json();
      return t.nodes[q.get('node')].exits.findIndex(e => e.to === {to!r});
    }})()""")
    assert idx >= 0, f'目前 node 沒有通往 {to} 的出口'
    page.evaluate(f"{HOTSPOTS}[{idx}].emit('click')")


def exit_target_labels(page):
    """目前 node 每個出口通往的 node 名稱（從 tour.json 算出）。"""
    return page.evaluate("""(async () => {
      const q = new URLSearchParams(location.search);
      const t = await (await fetch(`tours/${q.get('tour')}/tour.json`)).json();
      return t.nodes[q.get('node')].exits.map(e => t.nodes[e.to].label);
    })()""")


def test_loads_start_node(page, base_url):
    page.goto(base_url)
    wait_node(page, 'outside')
    assert 'node=outside' in page.url and 'tour=tpe-old-home' in page.url
    labels = page.evaluate(EXIT_LABELS)
    assert [l['value'] for l in labels] == exit_target_labels(page)
    assert page.errors == []


def test_exit_label_shows_on_hover(page, base_url):
    page.goto(base_url + '?node=hall2f')
    wait_node(page, 'hall2f')
    assert not any(l['visible'] for l in page.evaluate(EXIT_LABELS)), '門的名稱平常應該隱藏'
    page.evaluate(f"{HOTSPOTS}[0].emit('mouseenter')")
    assert [l['visible'] for l in page.evaluate(EXIT_LABELS)][0] is True
    page.evaluate(f"{HOTSPOTS}[0].emit('mouseleave')")
    assert not any(l['visible'] for l in page.evaluate(EXIT_LABELS))


def test_hide_hotspots_toggle(page, base_url):
    page.goto(base_url + '?node=hall2f')
    wait_node(page, 'hall2f')
    count = page.evaluate(f"{HOTSPOTS}.length")
    assert count > 0
    page.keyboard.press('h')
    assert page.evaluate("document.querySelectorAll('#world .hotspot').length") == 0
    assert page.text_content('#hideBtn') == '顯示標示'
    # 隱藏中換房，新房間也不顯示
    page.click('#teleportBtn')
    page.click('#teleportPanel .tp-room:not(.here)')
    page.wait_for_function("document.documentElement.dataset.node !== 'hall2f'")
    page.wait_for_timeout(300)
    assert page.evaluate("document.querySelectorAll('#world .hotspot').length") == 0
    page.click('#hideBtn')
    assert page.evaluate("document.querySelectorAll('#world .hotspot').length") > 0
    assert page.text_content('#hideBtn') == '隱藏標示'
    assert page.errors == []


def test_legacy_room_param(page, base_url):
    page.goto(base_url + '?room=kitchen')
    wait_node(page, 'kitchen')
    assert 'node=kitchen' in page.url and 'room=' not in page.url


def test_exit_and_history(page, base_url):
    page.goto(base_url + '?node=hall2f')
    wait_node(page, 'hall2f')
    click_exit(page, 'room201')
    wait_node(page, 'room201')
    page.go_back()
    wait_node(page, 'hall2f')
    page.go_forward()
    wait_node(page, 'room201')
    assert page.errors == []


def test_back_during_transition(page, base_url):
    page.goto(base_url + '?node=hall3f')
    wait_node(page, 'hall3f')
    click_exit(page, 'tatami')
    page.wait_for_timeout(150)   # 過場還沒結束就按上一頁
    page.go_back()
    page.wait_for_timeout(4000)
    wait_node(page, 'hall3f')
    assert 'node=hall3f' in page.url


def test_gpu_memory_stable(page, base_url):
    page.goto(base_url + '?node=hall2f')
    wait_node(page, 'hall2f')
    page.wait_for_timeout(1500)  # 等背景換成高解析度
    seen = {}
    for i in range(3):
        click_exit(page, 'room201'); wait_node(page, 'room201'); page.wait_for_timeout(1500)
        seen.setdefault('room201', []).append(page.evaluate(MEMORY))
        click_exit(page, 'hall2f'); wait_node(page, 'hall2f'); page.wait_for_timeout(1500)
        seen.setdefault('hall2f', []).append(page.evaluate(MEMORY))
    for node, counts in seen.items():
        assert counts[-1] == counts[0], f'{node} 的 GPU 資源在來回換房後增加：{counts}'
