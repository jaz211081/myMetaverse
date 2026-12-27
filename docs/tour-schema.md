# tour.json 規格（schemaVersion 1）

> 狀態：已實作（`objects` 除外，仍是草案）。驗證邏輯在 `site/js/core/validate.js`，改格式要兩邊一起改。
> 本檔是資料格式的唯一依據；格式變更要先改這裡（見 AGENTS.md「資料」規則）。

## 檔案位置

```
site/tours/index.json            導覽清單
site/tours/<tour-id>/tour.json   單一導覽
site/tours/<tour-id>/pano/       全景圖：<pano-id>@2k.webp、<pano-id>@4k.webp
site/tours/<tour-id>/images/     資訊點圖片：<image-id>.webp
```

`index.json`：

```json
{ "default": "tpe-old-home", "tours": [{ "id": "tpe-old-home", "title": "榜's World" }] }
```

網址：`?tour=<tour-id>&node=<node-id>`。省略 `tour` 時用 `default`，省略 `node` 時用該導覽的 `start`。

## 座標系（重要）

所有熱區位置與視角都以**全景圖本身**為準（image-space），與天空球怎麼擺放無關。

- 全景圖必須是 2:1 equirectangular（360°×180°）。
- `yaw`：度，範圍 (-180, 180]。`0` = 圖片水平正中央，**正值 = 向右**（圖片 x 增加的方向）。
- `pitch`：度，範圍 [-90, 90]。`0` = 水平線（圖片垂直正中央），正值 = 向上。
- 像素 ↔ 角度（W、H 為圖片寬高，與解析度無關）：
  - `yaw = (x / W - 0.5) * 360`
  - `pitch = (0.5 - y / H) * 180`

因為熱區跟著圖走，所以沒有天空球 `rotation` 欄位；「進房時面向哪裡」由 `initialView` / `arriveView` 決定，改它不會讓熱區偏掉。

## tour.json

```json
{
  "schemaVersion": 1,
  "id": "tpe-old-home",
  "title": "榜's World",
  "start": "outside",
  "floors": [
    { "id": "out", "label": "戶外" },
    { "id": "1f", "label": "1F" }
  ],
  "aiNotes": "給 AI 導覽的補充說明（房間清單會自動從 nodes 產生，不用重寫）",
  "nodes": {
    "hall1": {
      "label": "一樓大廳",
      "floor": "1f",
      "room": "大廳",
      "pano": "v2_126",
      "initialView": { "yaw": 0, "pitch": 0 },
      "exits": [
        { "to": "kitchen", "kind": "door", "yaw": 20, "pitch": -5, "arriveView": { "yaw": 90 } },
        { "to": "hall2f", "kind": "stairs", "yaw": 160, "pitch": 0 }
      ],
      "infos": [
        { "type": "text", "yaw": 0, "pitch": 0, "text": "一樓大廳：客廳與餐桌。", "image": "img_20261228-101500_a1b2c3" }
      ],
      "objects": []
    }
  }
}
```

### 頂層

| 欄位 | 必填 | 說明 |
|---|---|---|
| `schemaVersion` | ✔ | 整數。不相容變更時遞增，並遷移所有資料。 |
| `id` | ✔ | 導覽 id，須與資料夾名相同。發佈後不改名。 |
| `title` | ✔ | 顯示名稱。 |
| `start` | ✔ | 預設進入的 node id。 |
| `floors` | ✔ | 樓層清單，**陣列順序 = 跳轉面板的顯示順序**。 |
| `aiNotes` | | AI 導覽的補充知識。 |
| `nodes` | ✔ | 以 node id 為 key 的物件。 |

### node（一個拍攝點 = 一張全景圖）

一間房可以有多個 node（例如洗衣區與洗衣機特寫），用 `room` 分組。

| 欄位 | 必填 | 說明 |
|---|---|---|
| `label` | ✔ | 顯示名稱（門下方標籤、跳轉面板、toast）。 |
| `floor` | ✔ | 對應 `floors[].id`。 |
| `room` | | 所屬房間名稱，用於分組；省略時視為獨立房間。 |
| `pano` | ✔ | 全景圖 id，即 `pano/` 下不含 `@2k`／`@4k` 與副檔名的檔名。 |
| `initialView` | | 直接進入（網址、跳轉面板）時的視角，預設 `{yaw:0, pitch:0}`。 |
| `exits` | | 出口陣列，見下。 |
| `infos` | | 資訊點陣列，見下。 |
| `objects` | | 3D 互動物件陣列（草案），見下。 |

### exit

| 欄位 | 必填 | 說明 |
|---|---|---|
| `to` | ✔ | 目標 node id。 |
| `kind` | | `door`（預設）或 `stairs`，決定圖示。 |
| `yaw`、`pitch` | ✔ / | 門標記（圓形圖示）**中心**在本張全景圖中的位置（image-space），也就是在編輯模式點的那一點。`pitch` 預設 0。 |
| `arriveView` | | 走這個出口到目標 node 後的視角（**目標全景圖**的 image-space）。省略時用目標的 `initialView`。 |

### info

| 欄位 | 必填 | 說明 |
|---|---|---|
| `type` | ✔ | 目前只有 `text`（文字，可附一張圖片）。之後可擴充 `video`、`link`（各自定義欄位，不接受原始 HTML）。 |
| `yaw`、`pitch` | ✔ / | 資訊點圓圈中心的位置（image-space）。 |
| `text` | ✔（沒有 `image` 時） | 純文字，以 `textContent` 顯示。只有圖片時省略。 |
| `image` | | 圖片 id，即 `images/` 下不含 `.webp` 的檔名，只能用小寫英數、`_`、`-`（不是路徑）。和 `text` 可並存；點圖片會展開到全螢幕。 |

圖片由編輯模式上傳（`tools/serve.py --edit`）：轉成長邊 ≤ 2048 的 WebP、去除 EXIF／GPS，檔名自動產生、不覆蓋既有檔。
`image` 是選用欄位，只有 `text` 的舊資料不用改，所以 `schemaVersion` 不變。

### object（3D 互動物件）— 草案

> 尚未實作；第一次實作時定案並移除「草案」字樣。決策背景見 `docs/decisions/0001-viewer-stays-aframe.md`。

全景圖沒有深度，物件用「方向（image-space）＋與相機的距離」擺放，永遠畫在全景圖前面。

```json
{ "id": "radio", "model": "tours/tpe-old-home/models/radio.glb",
  "yaw": 35, "pitch": -12, "distance": 2.2, "scale": 1, "rotation": [0, 0, 0],
  "interaction": { "type": "info", "text": "爺爺的收音機。" } }
```

| 欄位 | 必填 | 說明 |
|---|---|---|
| `id` | ✔ | 同一個 node 內唯一，發佈後不改名。 |
| `model` | ✔ | `.glb` 路徑，相對於 `site/`。專屬模型放 `tours/<tour-id>/models/`，共用模型放 `assets/models/`。 |
| `yaw`、`pitch` | ✔ / | 方向（image-space），`pitch` 預設 0。 |
| `distance` | | 與相機的距離（公尺），預設 2.5。建議 1.5～5。 |
| `scale` | | 等比縮放，預設 1。 |
| `rotation` | | `[x, y, z]` 度，相對於「正面朝向相機」的姿態，預設 `[0, 0, 0]`。 |
| `interaction` | | 點擊行為：`info`（`text`）、`goto`（`to`：node id）、`link`（`url`）、`animation`（`clip`：模型內動畫名稱）。省略則不可點。 |

## 驗證規則（`site/js/core/validate.js`）

錯誤（必須修）：
- `start`、`exits[].to` 指向不存在的 node。
- `node.floor` 不在 `floors` 裡。
- 全景圖檔案不存在（`@2k` 與 `@4k` 都要有）；`objects[].model`、`infos[].image` 檔案不存在。
- 資訊點沒有 `text` 也沒有 `image`；`image` 不是合法的圖片 id。
- 同一個 node 內 `objects[].id` 重複。
- yaw / pitch 超出範圍；`schemaVersion` 不是本程式支援的版本。

檔案是否存在要發網路請求，由同檔的 `checkAssets()` 檢查：測試（`tests/test_tour_data.py`）會跑，瀏覽網站時不跑。
網站上遇到載不到的圖，說明框、編輯頁預覽與全螢幕都改顯示文字提示。

警告（要確認）：
- 從 `start` 走不到的 node。
- 單向出口：A → B 存在，但 B 沒有回到 A 的出口。
- 同一個 node 有兩個 `to` 相同的出口。

## 遷移紀錄

2026-12-12 從舊的 `js/rooms.js` 一次性轉換：世界座標 yaw 依實測換算成 image-space（`圖片 yaw = 世界 yaw + 90`），
`initialView.yaw` 設 90 以保持與舊版相同的進房畫面；舊的 `HOUSE_INFO` 放進 `aiNotes`。這些位置本來就是佔位值，要用編輯模式重新量。
同日把出口的定義改成「門圖示中心」，所有出口 `pitch` 由 0 改為 6（舊版門畫在出口座標上方約 6°），畫面不變。
