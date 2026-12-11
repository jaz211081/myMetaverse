// 右下角：AI 導覽聊天。房屋知識一律從導覽資料產生，不在這裡手寫。
import { on } from '../core/events.js';
import { floorLabel } from '../core/tour.js';

const HISTORY_LIMIT = 10;                  // 送給 AI 的最近對話則數
const SYNONYMS = { 廁所: '衛生間', 洗手間: '衛生間', 浴室: '衛生間', 客廳: '大廳', 陽台: '陽臺', 露台: '露臺' };

export function initChat({ button, win, log, input, send, close, tour, config }) {
  let currentId = null;
  const history = [];
  on('nodechange', ({ id }) => { currentId = id; });

  function say(text, who) {
    const d = document.createElement('div');
    d.className = 'ai-msg ' + (who || 'ai');
    d.textContent = text;
    log.appendChild(d);
    log.scrollTop = log.scrollHeight;
    return d;
  }

  button.addEventListener('click', () => {
    win.classList.toggle('open');
    if (!log.childElementCount) say('你好！我是這裡的 AI 導覽，可以問我房間在哪、樓層怎麼分。');
    if (win.classList.contains('open')) input.focus();
  });
  close.addEventListener('click', () => win.classList.remove('open'));

  function knowledge() {
    const lines = [`導覽名稱：${tour.title}`];
    const here = tour.nodes[currentId];
    if (here) lines.push(`使用者目前在：${floorLabel(tour, here.floor)}「${here.label}」`);
    for (const f of tour.floors) {
      const ns = Object.values(tour.nodes).filter(n => n.floor === f.id);
      if (!ns.length) continue;
      lines.push(`${f.label}：` + ns.map(n => n.label + (n.infos || []).map(i => i.text ? `（${i.text}）` : '').join('')).join('、'));
    }
    if (tour.aiNotes) lines.push('補充：' + tour.aiNotes);
    return lines.join('\n');
  }

  async function ask(q) {
    const messages = [
      { role: 'system', content: '你是這個 360° 虛擬導覽的導覽員，用繁體中文簡短回答。以下是導覽資料：\n' + knowledge() },
      ...history.slice(-HISTORY_LIMIT),
      { role: 'user', content: q },
    ];
    const body = { messages };
    if (config.aiModel) body.model = config.aiModel;
    const r = await fetch(config.aiEndpoint, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error('HTTP ' + r.status + (j.error && j.error.message ? '：' + j.error.message : ''));
    return (j.choices && j.choices[0] && j.choices[0].message && j.choices[0].message.content) || '(AI 沒有回覆)';
  }

  // 離線回覆：用提問裡的詞（兩字一組）比對 node 名稱與資訊文字
  function localAnswer(q) {
    let text = q;
    for (const [k, v] of Object.entries(SYNONYMS)) text = text.split(k).join(v);
    const grams = [];
    for (let i = 0; i < text.length - 1; i++) grams.push(text.slice(i, i + 2));
    const hits = Object.values(tour.nodes)
      .map(n => {
        const hay = [n.label, n.room || '', ...(n.infos || []).map(i => i.text || '')].join(' ');
        return { n, score: grams.filter(g => hay.includes(g)).length };
      })
      .filter(h => h.score)
      .sort((a, b) => b.score - a.score)
      .slice(0, 3);
    if (!hits.length) return '離線模式：我只能從房間名稱找答案，例如問「廚房在哪」。左上角按鈕可以看到所有房間。';
    return hits.map(h => `${floorLabel(tour, h.n.floor)}「${h.n.label}」`).join('、') + '，可以用左上角按鈕直接跳過去。';
  }

  function submit() {
    const q = input.value.trim();
    if (!q) return;
    input.value = '';
    say(q, 'me');
    const pending = say('思考中…');
    if (!config.aiEndpoint) {
      setTimeout(() => { pending.textContent = localAnswer(q); }, 200);
      return;
    }
    ask(q)
      .then(a => {
        pending.textContent = a;
        history.push({ role: 'user', content: q }, { role: 'assistant', content: a });
      })
      .catch(e => { pending.textContent = '呼叫 AI 失敗：' + e.message; });
  }
  input.addEventListener('keydown', e => { if (e.key === 'Enter') submit(); });
  send.addEventListener('click', submit);
}
