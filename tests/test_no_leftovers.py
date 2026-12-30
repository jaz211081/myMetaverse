"""測試用的伺服器不可以留在背景：測試程序被強制結束、或提早收尾時，都要跟著關掉。"""
import socket
import subprocess
import sys
import time

import pytest

from conftest import SITE

TESTS = SITE.parent / 'tests'
# 在另一個程序裡開伺服器，印出埠號後停住，等著被強制結束
START = {
    'conftest': "import conftest, inspect; g = inspect.unwrap(getattr(conftest.base_url, '__pytest_wrapped__', None) and conftest.base_url.__pytest_wrapped__.obj or conftest.base_url)(); print(next(g).rsplit(':', 1)[1].strip('/'), flush=True)",
    'edit_server': "import edit_server, pathlib; s = edit_server.EditServer(pathlib.Path(sys.argv[1]), '--edit'); print(s.port, flush=True)",
}


def listening(port):
    try:
        socket.create_connection(('127.0.0.1', port), timeout=0.3).close()
        return True
    except OSError:
        return False


def closed_within(port, seconds=10):
    end = time.time() + seconds
    while listening(port):
        if time.time() > end:
            return False
        time.sleep(0.1)
    return True


@pytest.mark.parametrize('kind', START)
def test_server_ends_when_tests_are_killed(kind, tmp_path):
    code = f'import sys, time; sys.path.insert(0, {str(TESTS)!r}); {START[kind]}; time.sleep(60)'
    p = subprocess.Popen([sys.executable, '-c', code, str(tmp_path / 'copy')], stdout=subprocess.PIPE, text=True)
    try:
        port = int(p.stdout.readline())
        assert listening(port)
    finally:
        p.kill()                   # 強制結束：收尾的程式完全沒有機會跑
        p.wait(10)
        p.stdout.close()
    assert closed_within(port), '伺服器留在背景了'


def test_server_ends_on_early_close():
    code = f"import sys; sys.path.insert(0, {str(TESTS)!r}); {START['conftest']}; g.close(); time_up = sys.stdin.read()"
    p = subprocess.Popen([sys.executable, '-c', code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        port = int(p.stdout.readline())
        assert closed_within(port), 'close() 之後伺服器還在'       # 這時開它的程序還活著
        assert p.poll() is None
    finally:
        p.kill()
        p.wait(10)
        p.stdin.close()
        p.stdout.close()
