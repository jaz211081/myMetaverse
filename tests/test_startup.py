"""啟動時有檔案抓不到：要顯示看得懂的提示和「重新載入」，不自動重試；按了之後能正常打開。"""
import pytest

from conftest import wait_node, tour

FILES = {
    'A-Frame': '**/aframe-v*.js',
    'three': '**/three.module.min.js',
    '進入點': '**/js/main.js',
    '被引用的模組': '**/js/ui/info.js',
    '導覽清單': '**/tours/index.json',
    '第一張全景圖': '**/pano/*.webp',
}


@pytest.mark.parametrize('pattern', FILES.values(), ids=FILES.keys())
def test_missing_file_shows_reload(page, base_url, pattern):
    asked = []

    def refuse(route):
        asked.append(route.request.url)
        route.abort('connectionrefused')

    page.route(pattern, refuse)
    page.goto(base_url)
    page.wait_for_selector('#loadError', state='visible')
    assert '重新載入' in page.inner_text('#loadError button') and '網站沒有載入完成' in page.inner_text('#loadError')
    before = len(asked)
    assert before
    page.wait_for_timeout(1500)
    assert len(asked) == before and page.is_visible('#loadError'), '不可以自動重試'

    page.unroute(pattern)
    page.click('#loadError button')                  # 真的點得到，沒有被別的東西蓋住
    wait_node(page, tour()['start'])
    assert page.is_hidden('#loadError')


def test_normal_start_has_no_error(page, base_url):
    page.goto(base_url)
    wait_node(page, tour()['start'])
    assert page.is_hidden('#loadError') and page.errors == []
