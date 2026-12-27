"""導覽資料驗證：直接在瀏覽器裡跑 site/js/core/validate.js（驗證邏輯只有那一份）。"""
import json
import subprocess
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / 'site'
TOURS = [t['id'] for t in json.loads((SITE / 'tours' / 'index.json').read_text(encoding='utf-8'))['tours']]

VALIDATE = """async (tourId) => {
  const v = await import('/js/core/validate.js');
  const t = await (await fetch(`/tours/${tourId}/tour.json`)).json();
  const r = v.validateTour(t);
  return { errors: r.errors.concat(await v.checkAssets(t, (u, o) => fetch('/' + u, o))), warnings: r.warnings };
}"""


@pytest.mark.parametrize('tour_id', TOURS)
def test_tour_is_valid(page, base_url, tour_id):
    page.goto(base_url + 'tours/index.json')  # 同源頁面即可 import 模組，不必載入整個場景
    result = page.evaluate(VALIDATE, tour_id)
    for w in result['warnings']:
        warnings.warn(w)  # 警告不讓測試失敗，但會列在 pytest 摘要裡
    assert result['errors'] == []


@pytest.mark.parametrize('tour_id', TOURS)
def test_tour_json_is_canonical(page, base_url, tour_id):
    """tour.json 必須是 serializeTour() 的輸出格式，編輯器存檔時才不會產生無關的 diff。"""
    page.goto(base_url + 'tours/index.json')
    text = (SITE / 'tours' / tour_id / 'tour.json').read_text(encoding='utf-8').replace('\r\n', '\n')
    canonical = page.evaluate("""async (text) => {
      const m = await import('/js/core/tour.js');
      return m.serializeTour(JSON.parse(text));
    }""", text)
    assert text == canonical


@pytest.mark.parametrize('tour_id', TOURS)
def test_every_node_walkable(tour_id):
    """只走門：從起點到得了每個 node，每個 node 也都走得回起點。"""
    tour = json.loads((SITE / 'tours' / tour_id / 'tour.json').read_text(encoding='utf-8'))
    out = {k: [e['to'] for e in n.get('exits', [])] for k, n in tour['nodes'].items()}
    back = {k: [a for a in out if k in out[a]] for k in out}
    for name, graph in (('從起點走不到', out), ('走不回起點', back)):
        seen, queue = {tour['start']}, [tour['start']]
        while queue:
            for to in graph[queue.pop()]:
                if to not in seen:
                    seen.add(to)
                    queue.append(to)
        assert set(out) - seen == set(), name


@pytest.mark.parametrize('tour_id', TOURS)
def test_pano_files_tracked(tour_id):
    """全景圖只提交 tour.json 有用到的（網站公開，不留多餘照片）。

    產生出來還沒選用的全景圖留在本機、不加入 git；選用後 commit 時要連同圖檔一起加。
    兩種不一致都只列警告：使用者可能正在編輯模式裡換圖。
    """
    try:
        out = subprocess.run(['git', 'ls-files', '--', f'site/tours/{tour_id}/pano/'],
                             cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip('沒有 git')
    tracked = {Path(f).name.split('@')[0] for f in out.splitlines() if f.endswith('.webp')}
    tour = json.loads((SITE / 'tours' / tour_id / 'tour.json').read_text(encoding='utf-8'))
    used = {n['pano'] for n in tour['nodes'].values()}
    missing = sorted(used - tracked)
    if missing:
        warnings.warn(f'{tour_id}：tour.json 用到但還沒加入 git 的全景圖（commit 時要一起加）：{"、".join(missing)}')
    unused = sorted(tracked - used)
    if unused:
        warnings.warn(f'{tour_id}：已加入 git 但 tour.json 沒用到的全景圖 {len(unused)} 張（空間調整完要刪掉）')
