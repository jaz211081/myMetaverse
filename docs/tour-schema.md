# tour.json 規格（schemaVersion 1）

> 狀態：已實作（`objects` 除外，仍是草案）。驗證邏輯在 `site/js/core/validate.js`，改格式要兩邊一起改。
> 本檔是資料格式的唯一依據；格式變更要先改這裡（見 AGENTS.md「資料」規則）。

## 檔案位置

```
site/tours/index.json            導覽清單
site/tours/<tour-id>/tour.json   單一導覽
site/tours/<tour-id>/pano/       全景圖：<pano-id>@2k.webp、<pano-id>@4k.webp
site/tours/<tour-id>/images/     資訊點圖片：<image-id>.webp
site/tours/<tour-id>/spaces/<space-id>/   3D 空間：shell.glb、props.glb、col.glb；烘好的另有 space.json 與光影圖、反射圖
site/tours/<tour-id>/materials/            3D 共用材質：materials.json 與它的貼圖
```

`index.json`：

```json
{ "default": "tpe-old-home", "tours": [{ "id": "tpe-old-home", "title": "榜's World" }] }
```

網址：`?tour=<tour-id>&node=<node-id>`。省略 `tour` 時用 `default`，省略 `node` 時用該導覽的 `start`。
省略 `view` 時一律先開照片（環景），`&view=3d` 才用 3D 顯示（連 `draft` 的空間也顯示），見「3D 空間」。
`&draft=1` 是從 3D 切到照片時自動加的：記住這個人看得到 `draft` 空間，重新整理後才切得回 3D。
`&quality=high`／`low` 把 3D 的畫質固定在最高／最低（比對截圖與測試用），省略時自動調整。
`&load=all` 一進來就把隔壁全部載完（驗收工具找最重畫面用），省略時走近才載。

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
| `spaces` | | 3D 空間，以 space id 為 key 的物件，見「3D 空間」。 |
| `nodes` | ✔ | 以 node id 為 key 的物件。 |

### node（一個拍攝點 = 一張全景圖）

一間房可以有多個 node（例如洗衣區與洗衣機特寫），用 `room` 分組。

| 欄位 | 必填 | 說明 |
|---|---|---|
| `label` | ✔ | 顯示名稱（門下方標籤、跳轉面板、toast）。 |
| `floor` | ✔ | 對應 `floors[].id`。 |
| `room` | | 所屬房間名稱，用於分組；省略時視為獨立房間。 |
| `pano` | ✔ | 全景圖 id，即 `pano/` 下不含 `@2k`／`@4k` 與副檔名的檔名。 |
| `space`、`eye`、`panoYaw`、`photoEye`、`photoUp` | | 這個 node 在 3D 空間裡的位置，見「3D 空間」。 |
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
| `at` | | 3D 位置 `[x, y, z]`，見「3D 空間」。 |
| `arriveView` | | 走這個出口到目標 node 後的視角（**目標全景圖**的 image-space）。省略時用目標的 `initialView`。 |

### info

| 欄位 | 必填 | 說明 |
|---|---|---|
| `type` | ✔ | 目前只有 `text`（文字，可附一張圖片）。之後可擴充 `video`、`link`（各自定義欄位，不接受原始 HTML）。 |
| `yaw`、`pitch` | ✔ / | 資訊點圓圈中心的位置（image-space）。 |
| `at` | | 3D 位置 `[x, y, z]`，見「3D 空間」。 |
| `text` | ✔（沒有 `image` 時） | 純文字，以 `textContent` 顯示。只有圖片時省略。 |
| `image` | | 圖片 id，即 `images/` 下不含 `.webp` 的檔名，只能用小寫英數、`_`、`-`（不是路徑）。和 `text` 可並存；點圖片會展開到全螢幕。 |

圖片由編輯模式上傳（`tools/serve.py --edit`）：轉成長邊 ≤ 2048 的 WebP、去除 EXIF／GPS，檔名自動產生、不覆蓋既有檔。
`image` 是選用欄位，只有 `text` 的舊資料不用改，所以 `schemaVersion` 不變。

### 3D 空間（選用）

> 狀態：已實作，已在無頭 Chromium（軟體繪圖）測過；還沒用真的顯示卡與手機測，網站上也還沒有空間資料。設計見 `docs/decisions/0002-house-3d.md`。

node 有 `space` 時，用 3D 模型取代全景圖，node 就是空間裡的一個站立位置。沒有這些欄位的 node 和以前完全一樣，所以 `schemaVersion` 不變。
`pano` 仍然必填：載入失敗、`view=pano`、編輯模式都用環景。

```json
{ "spaces": { "demo-a": { "floor": "1f", "status": "draft", "neighbors": ["demo-b"] } },
  "nodes": { "hall1": { "space": "demo-a", "eye": [1.5, 1.55, -2], "panoYaw": 0 } } }
```

（數值是假的範例。）座標是**全屋座標**：公尺、Y 朝上、−Z 朝屋內，所有空間共用一個原點。

| 欄位 | 必填 | 說明 |
|---|---|---|
| `spaces.<id>` | | 空間 id：小寫英數、`_`、`-`，發佈後不改名。 |
| `spaces.<id>.floor` | ✔ | 對應 `floors[].id`。 |
| `spaces.<id>.status` | ✔ | `ready`：訪客按切換鈕就看得到；`draft`：只有網址加 `?view=3d` 才顯示。 |
| `spaces.<id>.neighbors` | | 走得過去的相鄰空間，要雙向列出。樓梯這類沒有站點的空間也要列，否則不會載入、走不過去。兩邊之間沒有出口量過 `at` 時，一進來就先載。 |
| `spaces.<id>.sees` | | 沒有門擋住、站在裡面就看得到的隔壁，或穿過隔壁看得到的隔壁的隔壁（最先看到的排前面）。一進來就依序載入外殼與家具的形狀，家具的底色先貼小圖（占畫面 0.2% 以上才抓），大圖和其他貼圖走近才抓；高低差一層的（樓梯另一頭）等往那邊走、或走到一半才載。在樓梯上離開出發的那層 1.7 公尺後，那層只畫樓梯自己的 `sees` 和 `neighbors`，其他房間改畫簡化版（真的留在記憶體，折返就換回來）；沒列在樓梯或出發那間 `simple` 的不會換。預設開著的拉門也算；關著的門、門簾後面不算。 |
| `spaces.<id>.simple` | | 從這裡看得到、要先用「有顏色的簡化版」代替的空間 id 清單（不限 `neighbors`）。檔案是 `far/far-<空間 id>.glb`，全棟共用一份，只下載一次。這間能走動就抓；真的那間連家具形狀都到齊才換成真的（門窗在家具檔，比外殼晚到；人已經走進去的不等），離開再換回來。看得到隔壁的門窗時，那排門窗也要做進這一份。有簡化版的不再顯示 `backdrop_<空間 id>`；沒列的照樣用 `backdrop`；`backdrop` 裡列過的也留著，站在隔壁、隔壁沒列那一份時要靠它擋住。 |
| `spaces.<id>.simpleNear` | | `simple` 裡只在某個地點附近才看得到的：`{ "<空間 id>": [x, y, z] }`，地點是地面上的全屋座標。走近那裡才抓，提早多少由走路速度和網速算（`ahead.js`）；沒列的一進來就抓。例：只有站在樓梯口抬頭才看得到的上一層。 |
| `spaces.<id>.far` | | 從這裡看得到的窗外遠景包：`far-street`（對街）、`far-rear`（屋後），檔案是 `far/<名稱>.glb`，全屋共用。這間和 `sees` 都載好後才載，載過就留著。 |
| `spaces.<id>.hides` | | 腳踩在這間的某個範圍裡時，隔壁（或隔壁的隔壁：走樓梯時上下兩層會同時載著）哪些物件整個被牆擋住、不用畫：`{ "<隔壁 id>": { "parts": [物件名稱…], "area": [x 最小, z 最小, x 最大, z 最大] } }`（全屋座標）。不同物件的範圍不同時，隔壁 id 後面改放清單 `[{ parts, area }, …]`，範圍可以重疊。走出 `area` 的那一幀就畫回來。只列確認過從 `area` 每個走得到的位置都看不到的，並離看得到的位置（門口）至少 0.5 m。 |
| `spaces.<id>.autoDoors` | | 這間的自動門：`{ "door_<門>": { "at": [x, y, z], "near": 1.2, "openFrom": [空間 id…], "behind": [空間 id…] } }`。`at` 是門口地面（全屋座標）。平常關著，人走到 `near` 公尺（0.6～3）內才開，離開到 `near` + 0.5 公尺才關；站點本來就在 `near` 以內時先關著，往門走近才開。腳踩在 `openFrom` 列的空間裡就一直開著。門關著時，`behind` 列的空間不載入，只用簡化版（要列在 `simple`）。點門片是走過去，不能手動開關。 |
| `spaces.<id>.curtains` | | 門洞裡的門簾，點了走過去：`[{ "parts": [物件名稱…], "at": [x, y, z], "min": [x, y, z], "max": [x, y, z] }]`。寫在放門簾那個模型的空間。`at` 是門洞的地面；點到的位置要在 `min`～`max` 的長方體裡（都是全屋座標），因為同一個物件可能還有別的東西。離 3 公尺內、沒被牆或家具擋住才算；從門簾看得到地板的地方，仍走到點的那個位置。門洞有自動門時，`at` 要和 `autoDoors` 那扇相同。模型裡的物件改名要一起改。 |
| `spaces.<id>.fixed` | | `true`：固定站點。站在 `eye` 上只能轉頭、不能走動，眼睛就在 `eye` 的高度（不看地面，也不用 1.6 m）。給天花太低、站不直的地方用，靠出口標記進出。 |
| `spaces.<id>.bodyRadius` | | 碰到這間的牆和家具時，人的身體半徑（公尺，0.13～0.22），預設 0.22。只給東西堆得很滿、照實擺就走不過去的房間用。 |
| `spaces.<id>.slim` | | 只在一小塊範圍把身體半徑改小：`{ "area": [x 最小, z 最小, x 最大, z 最大], "radius": 0.15 }`（0.13～0.22，全屋座標）。離開範圍 0.25 公尺內慢慢恢復成這間原本的大小。 |
| `spaces.<id>.outsideLight` | | 被看的空間給所有其他空間的預設線性亮度倍率。正數，預設 1，走進這間時恢復 1。舊導覽未加方向設定且倍率均不超過 1 時沿用原本只調烘焙材質的行為。 |
| `spaces.<id>.viewLight` | | 站在這裡看其他空間的線性亮度倍率，格式為 `{"被看的空間代號": 正數}`。要連色調一起調時，正數換成 `[紅, 綠, 藍]` 三個正數（例如 `[0.3, 0.31, 0.48]`）；`skyFrom` 指到的那間只能用一個數。優先於對方的 `outsideLight`。反向另設，不能指定自己。 |
| `spaces.<id>.skyFrom` | | 指定本空間 `viewLight` 裡的一個空間代號，讓本空間整片漸層天空和所有 `far` 遠景包跟它用同一倍率。省略時窗外倍率為 1。簡化版 `simple` 仍跟它代替的空間。 |
| `spaces.<id>.viewFade` | | 走進或走出這個空間時，亮度漸變幾秒（0.45～3）。省略為 0.45；兩邊不同時用比較長的。明暗差很多的門口（例如 8 倍）才需要拉長。 |
| `spaces.<id>.baked` | | `true`：光影烘好了，要讀 `space.json` 與共用材質。省略＝灰模，用模型自己的顏色。 |
| `spaces.<id>.photo` | | `true`：這間有照片投影，家具出來以後多載一個 `photo.glb`（隔壁的走近才抓，大小寫在 `space.json` 的 `bytes.photo`），裡面的面直接貼現場照片。顏色已含現場光線，所以不乘光影圖、不做色調轉換，只跟著 `viewLight`／`outsideLight` 變亮變暗。輪廓用貼圖的透明度切（`alphaMode: MASK`）。被照片取代的物件不要留在 `props.glb`。載不到時只少這些面，其他照常。照片裡的文件、入鏡的人要先遮好。 |
| `spaces.<id>.generator` | | 測試用：改用程式產生的假房間（`test-a`～`test-e`），不讀檔案。只能用在 `draft`。 |
| `node.space`、`node.eye` | | 所在空間與眼睛位置，兩個要一起出現。站上去時以腳下的地面為準，眼高固定 1.6 m（不會高過碰撞高度，見 `collision.js` 的 `BODY`）。 |
| `node.panoYaw` | | 全景圖中朝向 −Z 的 yaw，預設 0。3D 裡的方向：θ = `yaw − panoYaw`，向量 = (sinθ·cos p, sin p, −cosθ·cos p)，所以 `initialView`／`arriveView` 兩種模式共用。照片和 3D 互相切換時也靠它保持看的方向，見 `docs/view-switch.md`。 |
| `node.photoEye`、`node.photoUp` | | 拍這張照片時鏡頭的位置 `[x, y, z]`（全屋座標，離 `eye` 2 公尺以內），和真正的「上」在照片裡的方向 `[右, 前, 上]`（長度 1；相機沒歪就是 `[0, 0, 1]`）。站上這一站時（從照片切到 3D、直接打開 3D、在 3D 裡換站），鏡頭先停在這裡，和照片同一個畫面；站著轉頭不變，一開始走動才平順回到 `eye` 的站立高度，不再降回去。用走的經過這一站不會被拉過來。沒寫、固定站、戴眼鏡直接進 3D 時就直接站著。`photoUp` 要和 `photoEye` 一起出現。 |
| `exits[].at`、`infos[].at` | | 標記的 3D 位置。省略時從 `eye` 沿 yaw／pitch 放在 2～2.4 m 外（可能在牆裡而看不到，正式資料要量）。離通往隔壁空間的出口 3 m 內會先載入隔壁，也靠 `at` 判斷。 |

檔案：`shell.glb`（外殼）、`col.glb`（簡化碰撞模型）必要，`props.glb`（家具）沒有就略過；`photo.glb`（照片投影）只在 `photo: true` 時載入。支援 meshopt 與 KTX2。

**從室內看出去的曝光**。例如在假房間 A 的空間設定中加上以下欄位，B 是窗外，C 是較暗的隔間。

```json
{
  "viewLight": {"demo-b": 4.5, "demo-c": 0.35},
  "skyFrom": "demo-b"
}
```

站在 A 時，A 的窗框和窗紗維持原亮度，B 及窗外一起變亮，C 變暗。每個物件依所屬模型決定。走進 B 時，若 B 沒有指定 `skyFrom`，天空與遠景都回到 1。曝光不改變空間的載入範圍，仍須在 A 列出看得到的遠景包。單一視角共用一片天空，不能讓兩扇窗各自採用不同的天空亮度。

人走動時以腳下空間為準，連續穩定約 80 毫秒才換目標，約 450 毫秒完成漸變。低幀率時每格最多推進 1/30 秒。直接跳站則在遮罩期間換好。先在線性空間乘倍率，再使用網站原有的色調轉換。平面倒影跟著調整，已烘好的反射圖不另行重算。簡化版與有指定對象的墊底模型沿用同一倍率，墊底仍保留原本的固定底色，無法還原正式材質細節。

**靠近淡出的掛物**：靜止的 GLB 節點可設 `extras.nearFade = true`，套用到該節點包含的網格。只有布要淡出時，掛鉤等不跟著淡出的東西要放在節點外。若同一件物品拆成多個節點，每個節點都要標記，並在同一份 GLB 內設相同的非空字串 `extras.nearFadeGroup`。省略群組時各節點獨立。這是節點設定，不能寫在材質上，也不要套在拉門、骨架動畫等會移動的物件上。

鏡頭距最近三角面 60 公分以外維持原貌，25 公分以內完全隱藏。這只改變繪製，不改點擊或碰撞。要能穿過的掛物不應加入 `col.glb`。實作和測試見[掛物淡出](near-fade.md)。

**拉門**：`props.glb` 的節點 `door_<門>_<片>` 有 extras `slide_axis`（`x`／`y`／`z`，本地軸）、`slide_open`、`slide_closed`（離滑軌起點幾公尺）就會動，檔案裡要停在打開的位置。
一開始就要關著的門，再加 `slide_start: "closed"`（檔案裡的位置不變，照樣停在打開的位置）；沒寫就是開著。只有一組光影圖時檔名一律用 `lm_open.png`，不管烘的時候門是開是關。
`col.glb` 裡 `col_door_<門>_<片>` 帶同樣的 extras，碰撞會跟著走。名稱去掉最後一段相同的是同一扇門，點任何一片就一起開關。門縫小於 0.6 m 不能過。

**轉軸門**：命名和拉門一樣，extras 改用 `turn_at`（轉軸位置 `[x, 高, z]`，全屋座標，軸是垂直的）、`turn_open`、`turn_closed`（離檔案裡的位置轉幾度，從上往下看逆時針是正的）。檔案停在哪一邊，那一邊就寫 0；第一次看到時照檔案裡的樣子。`col.glb` 的門片也要帶同樣的 extras。開到六成以上才過得去；打開時門片掃到人，門照開，那片門等人離開才開始擋。要自動開關，另外在 `autoDoors` 設定。

#### space.json（`baked` 的空間，由 `tools/build3d` 產生）

```json
{ "range": 8, "door": "demo-b/door_paper", "mirror": "M_floor_demo", "backdrop": "backdrop.glb",
  "lightmaps": { "open": ["lm_open@low.ktx2", "lm_open@2k.ktx2"], "closed": ["lm_closed@2k.ktx2"] },
  "probes": [{ "file": "probe_0.ktx2", "center": [1, 1.5, -2], "min": [0, 0, -4], "max": [2, 2.6, 0] }] }
```

| 欄位 | 說明 |
|---|---|
| `range` | 光影圖與反射圖的編碼倍率，檔案 = sRGB(值 ÷ `range`)，預設 8。 |
| `lightmaps.open` | 平常（門打開）的光影圖，用第二組 UV。由低畫質到高畫質：先顯示第一張，最後一張在背景載入。省略＝沒有烘光，用即時燈光。 |
| `lightmaps.closed`、`door` | 門關上的光影圖，與影響它的門（`空間 id/door_名稱`，可以在別的空間）。兩個要一起出現；第一次碰門才下載，只抓最後一張，所以只放一張就好。平常就關著的門，一進來兩份都會下載，算進走進大小。 |
| `probes` | 反射圖，最多 2 張，交界處慢慢換過去。兩個空間的地板相連、交界看得到一條直線色差時，第二張可以列隔壁的（`../<隔壁 id>/probe_0.ktx2`），兩間都要列。等距圓柱、畫面中央朝 −Z、**第一列是畫面最下面**。`center`、`min`、`max` 是全屋座標。 |
| `backdrop` | 固定是 `backdrop.glb`：隔壁載好之前放在門洞外的粗略模型，免得看到一片空白。不受光，亮度 = 頂點顏色（線性）× 節點 extras 的 `color_scale`。節點取名 `backdrop_<隔壁的空間 id>`，那間載好就藏起來；屋外那塊叫 `backdrop_outside`，等外觀模型載好才藏；對街那塊叫 `backdrop_far-street`，遠景包載好就藏。`tools/check_space.py` 規定 `sees` 的每一間都要有一塊、名稱都要對得到空間。來源資料夾有這個檔就會自動寫入。 |
| `lights` | 燈的位置（全屋座標，最多 4 個），由壓縮工具從 `M_lamp_glass` 的燈罩算出來。給有 `relief` 的材質用。 |
| `bounds`、`bytes`、`materials` | 壓縮時自動算，給「多早開始抓這個隔壁」用：範圍（`min`、`max`）、各階段的下載量（`first` 能走進去、`shape` 家具形狀、`detail` 高品質光影圖，不含共用材質）、外殼（`shell`）與家具（`props`）用到的材質。三個都有才會照走路速度與 10 Mbps 推算；省略時看出口的 `at`。 |
| `mirror` | 哪個材質的地板做平面反射（只有電腦）。地板要是同一個高度的平面。 |

#### far/（窗外遠景，全屋共用）

每包一個 `.glb`，全屋座標，一個網格、一個材質（一次繪製），沒有碰撞、不受光。亮度 = 底色貼圖 × 頂點顏色（可省略）× 節點 extras 的 `color_scale`。貼圖照材質名稱從 `materials.json` 找，兩包共用同一張。

#### materials.json（全屋共用）

材質名稱（和模型裡的相同）→ 設定。沒列出的材質用模型裡的顏色、粗糙度與金屬度。

**變色版**：GLB 材質的 extras 有 `texture`（另一個材質的名稱）時，用那個材質的貼圖與設定，再乘 GLB 的 `baseColorFactor`。貼圖只下載、只占一份記憶體，不用另外列；要不同的設定才用變色版自己的名稱列出。

**進地板倒影**：電腦版的地板即時倒影只畫外殼、燈、門、窗簾和半透明的東西。其他一定要出現在倒影裡的（例如固定打開、擋在亮窗前的門片），GLB 節點的 extras 寫 `mirror: true`。每件都會多畫一次，只標少數幾件。

**借別間的反射圖**：GLB 材質的 extras 有 `probe`（空間 id，如 `outside`）時，用那個空間的反射圖和範圍（有兩張就照位置取用），不用自己這間的。大門朝外那一面的金屬和玻璃要映出騎樓時用。只抓一份，兩間都用到也不會重複下載；抓不到就用自己這間的。

**跟別間一樣亮**：GLB 材質的 extras 有 `lightAs`（空間 id，如 `outside`）時，這個材質的明暗跟那個空間，不跟自己這間。`viewLight` 會把整間一起壓暗，大門朝外那一面的鋁框、玻璃要標 `"lightAs": "outside"`，站在騎樓看才不會變黑。朝屋裡那一面要用另一個材質，不要標。

| 欄位 | 說明 |
|---|---|
| `basecolor`、`normal`、`arm` | 貼圖檔名。ARM 只讀 R（AO）與 G（粗糙度）。 |
| `roughness`、`metalness`、`normalScale`、`opacity` | 覆蓋數值。有 ARM 時粗糙度預設 1（完全照貼圖）、金屬度預設 0（有 `metal` 時照貼圖）。 |
| `metal` | `true`＝ARM 的藍色有金屬（鏡子、門把、燈架），網頁要讀它。壓縮時自動判斷；省略就當成全部不是金屬。 |
| `small` | 底色的小圖檔名（長邊四分之一，原圖 1024 以上才有），壓縮時自動做。站在隔壁時先用它；走近到看得出模糊之前換成 `basecolor`，走進去一律用 `basecolor`。省略時隔壁也直接用 `basecolor`。 |
| `average` | 貼圖的平均色，壓縮時自動算：`basecolor`、`arm` 各是 `[r, g, b]`（0～255，和貼圖同樣的編碼；底色有透明度時多第 4 個數）。第 4 個數低於 64 的當作污漬：底色圖載不到時整層不畫。家具的貼圖下載完之前先用它；省略時等貼圖到了才顯示。 |
| `bytes` | 這個材質的貼圖合計多大，壓縮時自動算。 |
| `blend` | `true`：半透明混合（竹紋紙、窗紗），不透明度看底色的 alpha 與 `opacity`。貼圖已經有 alpha 就不要再寫 `opacity`。 |
| `relief` | `true`：依 `space.json` 的 `lights` 補回凹凸的明暗（光影圖沒有方向，凹凸會變平）：法線貼圖的，以及比光影圖一格還細的模型起伏（線板的溝；壓縮時把「一格裡的平均方向」存成頂點屬性 `_FLAT`，畫得出來的寬面不受影響）。每盞燈多幾個運算，只給凹凸明顯的材質用，例如浮雕天花、木作線板。 |
| `paper` | 會透光的花紋紙：這側的光照反射率、另一側的光照透光率，花紋深淺才會跟著門開關變。`cover` 花紋占的面積、`front` 這側反射出來的亮度（對 Blender 調）、`leaf`／`base` 花紋與紙底各自的 `color`（底色貼圖，線性）、`reflect`、`transmit`。 |

在 3D 裡走動時，最近的 node 會變成目前位置：同一個空間內只改網址，走進另一個空間才增加一筆上一頁紀錄。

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
- `spaces` 的 floor、status、neighbors 不正確或不是雙向；`sees` 列的不是隔壁或隔壁的隔壁；`far` 不是 `far-` 開頭的名稱清單，或檔案不存在；`simple` 列了自己或不存在的空間，或檔案不存在；`simpleNear` 的空間沒列在 `simple`，或地點不是 3 個數字；`hides` 列的不是隔壁或隔壁的隔壁，或 `parts`、`area` 格式不對；`autoDoors` 的名稱、`at`、`near` 或空間清單不對；`curtains` 的 `parts`、`at`、`min` 或 `max` 不對；`fixed` 不是 true／false；`bodyRadius` 不在 0.13～0.22；`slim` 的 `area` 或 `radius` 不對；`outsideLight` 或 `viewLight` 的倍率不是正數、`viewLight` 指向自己或不存在的空間、`skyFrom` 沒列在 `viewLight`、`viewFade` 不在 0.45～3；`node.space` 不存在；`space` 與 `eye` 沒有一起出現；`eye`／`at` 不是 3 個數字；`generator` 用在 `ready`。
- 沒有 `generator` 的空間缺少 `shell.glb` 或 `col.glb`。
- `baked` 的空間：`space.json` 或 `materials.json` 列出的檔案不存在，或 `space.json` 的內容不符合上表。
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
