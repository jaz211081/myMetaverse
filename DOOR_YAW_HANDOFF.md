# 門熱區（exits yaw）校準交接說明

> ⚠️ **暫停使用（2026-12-12）**：本文件描述的是舊的世界座標 yaw 校準流程。
> 專案將改用以全景圖為準的座標（見 `docs/tour-schema.md`），並由編輯模式取代截圖校準，
> 在此之前**不要依本文件大量校準 yaw**（見 `AGENTS.md`「動手前必知」）。遷移完成後刪除本檔。

> 給接手處理「出口門圖示要對齊全景圖裡實際門位置」的 AI／人。
> 產生日期：2026-06。環境：Windows、Python 3.12（已裝 opencv-python-headless）、
> Chrome CDP `http://localhost:9222`、專案伺服器 `python -m http.server 8765`（專案根目錄）。

## 目標

`js/rooms.js` 每個房間的 `exits: [{ to, icon, yaw }]`。`yaw` 是門圖示在 360° 空間中的水平角度，
**目前多為佔位值（0 / 平均分佈），跟全景圖裡真實的門位置不符**，需要逐房校準。
資訊熱區 `infos` 的 yaw 也是佔位值，可一併處理（優先序較低）。

## 現況

- `scene.html` + `js/scene-app.js` + `js/rooms.js` + `css/scene.css`：資料驱动的新場景頁。
- 出口圖示已換成 `images/door-icon.png`（木門），渲染在 `scene-app.js` 的 `goTo()`（「出口熱區」段）：
  - 門寬 0.5、高 0.875、距離 `d=2.0`、中心 y=0.22、標籤在 y=-0.38。
  - icon 位置公式：`position: sin(yawR)*d, y, -cos(yawR)*d`；`rotation: 0 -yaw 0`（`faceCam()`，正面朝向相機）。
- 全景圖：`images/web/v2_*.webp`（4096×2048 equirectangular，360° 對應全寬）。
- 天空球 rotation 全部為 0（`rooms.js` 的 `rotation` 欄位），`[` `]` 鍵可現場調 yaw 並 toast 顯示數值。

## 座標系統（重要，實測驗證過）

- 出口 `yaw` 的**正方向 = 視角向右**（clockwise from above）。
  - `yaw: 0` → 正前方；`yaw: 90` → 右邊；`yaw: 180` → 後面。
- 全景圖 x 分率 f（0~1）↔ 世界 yaw 的換算是**線性的**，但起點偏移取決於每張拍照時的站位方向，
  **沒有全域常數**，必須逐張圖實測（这就是為什麼現在是佔位值）。
- 實測有效的校準鏈：把相機 rotation 設成 `0 -yaw 0`（並關掉 look-controls），
  該出口的 icon 一定精確置中（實測 iconX=0.500）。所以「門在畫面中偏離中心幾度」
  就是 yaw 要修的增量（向右偏 → yaw 加；向左偏 → yaw 減）。

## 工具

專案根目錄的 `tools_calibrate_doors.py`（從 Orca scratch 搬過來的）：對 `rooms.js` 每個 exit 拍一張「icon 置中」的截圖，疊每 10° 格線 +
紅色 icon 中心線，輸出 `_calib_out/calib_sheet_XX.jpg`（每張 6 格）。
- 用法：先開 `python -m http.server 8765`（專案根目錄）與 CDP Chrome，再 `python calibrate.py`。

## 建議流程（每個 exit）

1. 看 `calib_sheet_XX.jpg` 該格：紅色線 = icon 目前位置；找出全景中真實的門。
2. 用格線讀門偏離紅線的角度 Δ（右正左負，10°/格）。
3. `新 yaw = 舊 yaw + Δ`，改 `js/rooms.js`。
4. 重拍該 exit 確認門置中於紅線。
5. 也可用地面線索交叉驗證：門偏右 → 下一房（to 目標）的預設視角大致也該是這個方向。

## 已知問題 / 待辦

- **foyer 的 `hall1` exit（yaw 0）投影異常**（iconX≈0.21 而非 0.5），重跑時才發生一次，
  疑似 tick 時序問題；若再見，投影前要等 A-Frame tick（設完 rotation 後 wait ~350ms 再 project）。
- 全景圖裡「哪一個門開向哪個房間」需要看圖判斷（有些門是更衣室／儲藏間，不是 exits）。
- 部分房間只有一張全景但實際有多個門（hall1 有 5 個 exits），若全景中找不到對應門，
  用相鄰房間的全景圖（`to` 目標房間的 `sky`）反向推。
- 修完 yaw 後可順手評估 `rotation` 欄位：若某張圖整場方向感不對，用 `[`/`]` 調 sky rotation 比逐個改 yaw 快。

## 驗證

改完後：`http://localhost:8765/scene.html?room=<id>`，看門圖示是否叠在真實门上；
點門會播「穿門推進＋淡出」動畫進目標房間（`enterRoom(roomId, zoom=true)`）。