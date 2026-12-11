# 0001 viewer 繼續使用 A-Frame

- 日期：2026-12-12
- 狀態：已決定

## 背景

長期方向在「純全景導覽」與「VR／3D／多人」之間未定，影響 viewer 用哪套函式庫。
專門的全景函式庫（Photo Sphere Viewer、Marzipano）內建熱點、分塊多解析度、陀螺儀，寫起來省事；
A-Frame / three.js 則能自由放 3D 物件與做 VR。

## 決定

使用者確認方向是：**全景導覽為主，但會放許多 3D 互動物件**。viewer 繼續使用 A-Frame（底層 three.js）。

## 理由

- 3D 互動物件（glTF 模型、動畫、點擊互動）是 A-Frame 的強項；純全景函式庫要擴充 3D 很彆扭。
- 現有程式已經是 A-Frame，遷移成本最低；之後要做 VR 頭戴也不用換。

## 取捨與後續

- 全景圖的分塊多解析度、陀螺儀等要自己做（先用 2k / 4k 兩種解析度依裝置選圖）。
- 仍維持「只有 `site/js/viewer/` 可以碰 AFRAME / THREE」：萬一以後要改成直接用 three.js，只動 viewer。
- 3D 物件的資料格式見 `docs/tour-schema.md` 的 `objects`（草案）。
