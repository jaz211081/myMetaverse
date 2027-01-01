// 下載檔案：太久沒有進度就中止並重抓，次數有限。3D 的檔案、全景圖、導覽資料都走這裡。
//
// 「沒進度」看的是整條網路，不是單一檔案：瀏覽器一次只讓幾個檔案真的在傳，其他的在排隊，一個 byte 都還沒收到是正常的。
// 所以任何一個檔案收到資料，大家都重新計時；全部都安靜才算停住。慢但有在前進的永遠不會被中止，也沒有總時間上限。
// 計時用「每秒數一下」而不是看時鐘：手機鎖螢幕、程式忙著解壓縮時不會數，醒來才不會一次誤殺全部。
const QUIET_S = [8, 8, 9];     // 每一次各等幾秒沒有進度。加上中間的等待共 29 秒，在「仍在載入」（30 秒）出現之前就有結果
const PAUSE_MS = [1000, 3000]; // 重抓前先等一下，網路剛斷的時候馬上重抓多半也會失敗
const OFFLINE_MS = 20000;      // 裝置說自己沒有網路時，fetch 會立刻失敗，三次一下就用完：先等網路回來再抓，每個檔案總共最多等這麼久

const jobs = new Set(), listeners = new Set(), failed = new Set();      // failed：重抓完還是失敗、之後也沒有成功過的網址
let ticking = 0, total = 0;

function tick() {
  for (const j of jobs) if (++j.quiet >= j.limit) j.stop(new Error(`${j.limit} 秒沒有進度`));
}
function progress(bytes) {
  total += bytes;
  for (const j of jobs) j.quiet = 0;
}

// 到目前為止總共收到多少 bytes：給「載入有沒有在前進」用
export const received = () => total;
// 重抓完還是失敗時呼叫 fn()。檔案不存在（404）不算，重抓也沒有用
export const onGiveUp = fn => listeners.add(fn);
export const missing = {
  get size() { return failed.size; },
  has: url => failed.has(String(url)),
  clear: () => failed.clear(),
  // 再抓一次，全部成功才完成（檔案留在瀏覽器快取裡，之後重載就拿得到）
  refetch: () => Promise.all([...failed].map(url => download(url, { quiet: true }))),
};

async function once(url, limit, signal, onProgress) {
  const ctl = new AbortController(), job = { quiet: 0, limit, stop: e => ctl.abort(e) }, quit = () => ctl.abort(signal.reason);
  signal?.throwIfAborted();
  signal?.addEventListener('abort', quit);
  jobs.add(job);
  ticking ||= setInterval(tick, 1000);
  try {
    const r = await fetch(url, { signal: ctl.signal });
    if (!r.ok) throw Object.assign(new Error(`讀取 ${url} 失敗：HTTP ${r.status}`), { final: r.status < 500 && r.status !== 408 && r.status !== 429 });
    progress(0);
    // 壓縮傳輸時 content-length 是壓縮後的大小，和收到的對不上，只能當大概
    const size = Number(r.headers.get('content-length')) || 0, parts = [], reader = r.body.getReader();
    let got = 0;
    for (let part; !(part = await reader.read()).done;) {
      parts.push(part.value);
      got += part.value.length;
      progress(part.value.length);
      if (size && onProgress) onProgress(Math.min(1, got / size));
    }
    return new Blob(parts, { type: r.headers.get('content-type') || '' });
  } finally {
    jobs.delete(job);
    signal?.removeEventListener('abort', quit);
    if (!jobs.size) { clearInterval(ticking); ticking = 0; }
  }
}

// 等網路回來。回傳等了幾毫秒
async function backOnline(most) {
  const t = performance.now();
  if (navigator.onLine || most <= 0) return 0;
  await new Promise(done => {
    const timer = setTimeout(finish, most);
    function finish() { clearTimeout(timer); removeEventListener('online', finish); done(); }
    addEventListener('online', finish);
  });
  return performance.now() - t;
}

// 回傳 Blob。失敗丟錯。quiet：背景先抓的，失敗不用告訴使用者；signal：不要了
export async function download(url, { onProgress, signal, quiet = false } = {}) {
  let patience = OFFLINE_MS;
  for (let i = 0; ; i++) {
    try {
      const data = await once(url, QUIET_S[i], signal, onProgress);
      failed.delete(String(url));
      return data;
    } catch (e) {
      if (e.final || signal?.aborted) throw e;
      if (i === QUIET_S.length - 1) {
        if (!quiet) { failed.add(String(url)); listeners.forEach(fn => fn()); }
        throw new Error(`下載 ${url} 失敗，試了 ${i + 1} 次：${e.message}`);
      }
      console.warn(`[download] ${url} 第 ${i + 1} 次沒有成功（${e.message}），重抓`);
      patience -= await backOnline(patience);
      await new Promise(done => setTimeout(done, PAUSE_MS[i]));
    }
  }
}
export const downloadJSON = async (url, options) => JSON.parse(await (await download(url, options)).text());

// 動態載入程式檔：import() 卡住時不能中止，之後同一個網址也會一直卡。所以先用 download() 把它和它引用的檔案抓進瀏覽器快取，再 import
const IMPORTS = /^(?:import|export)\b[^'";=()]*['"]([^'"]+)['"]/gm;
const texts = new Map();
async function warm(url, seen) {
  if (seen.has(url)) return;
  seen.add(url);
  if (!texts.has(url)) texts.set(url, download(url).then(b => b.text()).catch(e => { texts.delete(url); throw e; }));
  const names = [...(await texts.get(url)).matchAll(IMPORTS)].map(m => m[1]).filter(n => n !== 'three');      // three 開站時就載好了
  await Promise.all(names.map(n => warm(n.startsWith('.') ? new URL(n, url).href : import.meta.resolve(n), seen)));
}
const modules = new Map();
// url：完整網址，或 importmap 裡的名稱
export function loadModule(url) {
  const href = import.meta.resolve(String(url));
  if (!modules.has(href)) modules.set(href, warm(href, new Set()).then(() => { texts.clear(); return import(href); }).catch(e => { modules.delete(href); throw e; }));
  return modules.get(href);
}
