"""校準：每個出口拍一張圖（icon 置中），疊 10° 格線 + 紅色 icon 線。
輸出 sheets（每張 6 格）+ calib.json（icon 精確螢幕位置）。"""
import json, math, io, re
from playwright.sync_api import sync_playwright
from PIL import Image, ImageDraw

ROOT = r'D:\GitHub\myMetaverse'
SH = r'C:\Users\User\AppData\Roaming\orca\chat-scratch\aa07d60400faddcec008ef60eebe0be4'

# 讀 rooms.js 的 exits
src = open(ROOT + r'\js\rooms.js', encoding='utf-8').read()
rooms = {}
for m in re.finditer(r"(\w+):\s*\{\s*label:\s*'([^']*)'.*?sky:\s*'(\w+)'.*?exits:\s*\[(.*?)\]", src, re.S):
    rid, label, sky, ex = m.groups()
    exits = re.findall(r"\{\s*to:\s*'(\w+)'[^}]*?yaw:\s*(-?[\d.]+)", ex)
    rooms[rid] = {'label': label, 'sky': sky, 'exits': exits}

shots = []  # (key, PIL image)
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp('http://localhost:9222')
    page = b.contexts[0].new_page()
    for rid, room in rooms.items():
        for idx, (to, yaw) in enumerate(room['exits']):
            page.goto(f'http://localhost:8765/scene.html?room={rid}')
            page.wait_for_timeout(2600)
            T = -float(yaw)  # 讓 icon 置中
            info = page.evaluate(f"""(() => {{
              const scene = document.querySelector('a-scene');
              const cam = document.querySelector('#camera');
              cam.setAttribute('look-controls', 'enabled', false);
              cam.setAttribute('rotation', '0 {T} 0');
              const c = cam.components.camera.data;
              const aspect = scene.canvas.width / scene.canvas.height;
              const fovx = 2 * Math.atan(Math.tan(c.fov * Math.PI / 360) * aspect) * 180 / Math.PI;
              return {{ fovx: fovx }};
            }})()""")
            page.wait_for_timeout(350)  # 等 A-Frame tick 更新 camera matrix
            info['sx'] = page.evaluate(f"""(() => {{
              const scene = document.querySelector('a-scene');
              const e = [...document.querySelectorAll('#world a-image.hotspot')][{idx}];
              const wp = e.object3D.getWorldPosition(new THREE.Vector3());
              wp.project(scene.camera);
              return (wp.x + 1) / 2;
            }})()""")
            page.wait_for_timeout(400)
            raw = Image.open(io.BytesIO(page.screenshot())).convert('RGB')
            # 疊格線：每 10° 一條，中央 0° 白線，icon 位置紅線
            d = ImageDraw.Draw(raw)
            W, H = raw.size
            fovx = info['fovx']
            def x_of(off):
                ndc = math.tan(math.radians(off)) / math.tan(math.radians(fovx / 2))
                return (ndc + 1) / 2 * W
            off = -60
            while off <= 60:
                x = x_of(off)
                col = (255, 255, 255) if off == 0 else (255, 255, 255)
                d.line([(x, 0), (x, H)], fill=col, width=1)
                if off % 30 == 0:
                    d.text((x + 3, 4), f'{off:+d}', fill=(255, 255, 0))
                off += 10
            xi = info['sx'] * W
            d.line([(xi, 0), (xi, H)], fill=(255, 40, 40), width=3)
            # 裁中段（門口都在視平線附近）
            band = raw.crop((0, int(H*0.18), W, int(H*0.82)))
            band.thumbnail((420, 420))
            shots.append((f'{rid}|{to}|yaw{yaw}', band, info))
            print(rid, to, yaw, 'iconX=%.3f' % info['sx'])
    page.close()

# 組 sheet：每張 6 格（2x3）
cell_w, cell_h = 420, 170
per = 6
cols, rows = 2, 3
for i in range(0, len(shots), per):
    chunk = shots[i:i+per]
    sheet = Image.new('RGB', (cols*cell_w + 10, rows*cell_h + 24), '#111')
    dd = ImageDraw.Draw(sheet)
    for j, (key, im, _) in enumerate(chunk):
        cx, cy = (j % cols)*cell_w + 5, (j // cols)*cell_h + 20
        im2 = im.copy(); im2.thumbnail((cell_w-4, cell_h-18))
        sheet.paste(im2, (cx, cy))
        dd.text((cx+2, cy-16), key, fill=(0, 255, 180))
    sheet.save(SH + fr'\calib_sheet_{i//per:02d}.jpg', quality=88)

json.dump({k: {'iconSx': info['sx'], 'fovx': info['fovx']} for k, _, info in shots},
          open(SH + r'\calib.json', 'w'), indent=1)
print('total exits:', len(shots))