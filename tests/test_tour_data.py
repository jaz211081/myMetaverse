"""導覽資料驗證：直接在瀏覽器裡跑 site/js/core/validate.js（驗證邏輯只有那一份）。"""
import json
import warnings
from pathlib import Path

import pytest

SITE = Path(__file__).resolve().parent.parent / 'site'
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
