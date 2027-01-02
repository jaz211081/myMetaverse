// 網站設定。這個檔案會公開發佈：絕對不要放 API key。
export const CONFIG = {
  // AI 聊天：填「自己的後端 proxy」網址（OpenAI 相容的 chat/completions 格式），
  // 由 proxy 持有金鑰與決定模型。留空則使用離線的關鍵字回覆。
  aiEndpoint: '',
  aiModel: '',        // 選填；proxy 不需要就留空
  // 直接打開 3D、在 3D 裡換站時，鏡頭先停在那一站拍照的高度，一開始走才站起來。
  // 改成 false：直接站著（從照片切過來不受影響，一直是先停在拍照的位置）。
  startAtPhotoHeight: false,
};
