// 網站設定。這個檔案會公開發佈：絕對不要放 API key。
export const CONFIG = {
  // AI 聊天：填「自己的後端 proxy」網址（OpenAI 相容的 chat/completions 格式），
  // 由 proxy 持有金鑰與決定模型。留空則使用離線的關鍵字回覆。
  aiEndpoint: '',
  aiModel: '',        // 選填；proxy 不需要就留空
};
