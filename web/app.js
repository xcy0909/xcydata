/* StoryCanvas 前端逻辑 —— 原生 JS，无构建步骤 */

const STYLES = [
  { key: 'japanese', label: '日式漫画' },
  { key: 'retro', label: '复古美漫' },
  { key: 'watercolor', label: '水彩绘本' },
  { key: 'noir', label: '黑白电影感' },
  { key: 'cyber', label: '赛博霓虹' },
];

const QUICK_THEMES = [
  '深夜末班地铁，一只流浪猫跟着女孩上了车，它脖子上挂着一把钥匙',
  '废弃观测站里，老机器人陪小机器人等第七次日落',
  '便利店最后一盏灯，收银员和一只会说话的乌鸦打了个赌',
];

const state = {
  cfg: { hasKey: false },
  demo: [],
  caseIndex: 0,
  story: null,
  theme: '',
  style: 'japanese',
  withCards: true,
  busy: false,
  compare: false,
};

const $ = (sel) => document.querySelector(sel);
const el = (id) => document.getElementById(id);

/* ------------------------------------------------------------------ 工具 */

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));
}

function styleLabel(key) {
  const s = STYLES.find((x) => x.key === key);
  return s ? s.label : '日式漫画';
}

function toast(msg, ms = 3200) {
  const old = document.querySelector('.toast');
  if (old) old.remove();
  const node = document.createElement('div');
  node.className = 'toast';
  node.textContent = msg;
  document.body.appendChild(node);
  setTimeout(() => node.remove(), ms);
}

async function api(path, body) {
  const res = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  });
  let data;
  try {
    data = await res.json();
  } catch (e) {
    throw new Error('服务器响应异常（' + res.status + '）');
  }
  if (!data.ok) throw new Error(data.error || '请求失败');
  return data;
}

/* ------------------------------------------------------------------ 初始化 */

async function init() {
  renderStyleChips();
  renderQuickThemes();
  bindEvents();

  try {
    const cfg = await (await fetch('/api/config')).json();
    state.cfg = cfg;
    updateModeBadge();
    if (cfg.hasKey) {
      el('cfgBaseUrl').value = cfg.baseUrl || '';
      el('cfgChatModel').value = cfg.chatModel || '';
      el('cfgImageModel').value = cfg.imageModel || '';
    }
  } catch (e) {
    toast('本地服务未就绪，请先运行 python server.py');
  }

  try {
    const res = await (await fetch('/api/demo')).json();
    state.demo = res.stories || [];
  } catch (e) {
    state.demo = [];
  }

  // 没接入模型时，直接展示内置成品，避免打开是一片空白
  const hash = location.hash.replace('#', '');
  if (state.demo.length && (hash === 'compare' || hash === 'branch' || !state.cfg.hasKey)) {
    loadDemo(0, { silent: true });
    if (hash === 'compare') {
      state.compare = true;
      render();
    } else if (hash === 'branch') {
      pickBranch(0);
    }
  }
}

function updateModeBadge() {
  const badge = el('modeBadge');
  if (state.cfg.hasKey) {
    badge.className = 'badge badge-live';
    badge.textContent = '在线生成';
  } else {
    badge.className = 'badge badge-demo';
    badge.textContent = '离线演示';
  }
}

function renderStyleChips() {
  const box = el('styleChips');
  box.innerHTML = STYLES.map(
    (s) => `<button type="button" class="style-chip${s.key === state.style ? ' active' : ''}" data-style="${s.key}">${s.label}</button>`
  ).join('');
  box.querySelectorAll('.style-chip').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.style = btn.dataset.style;
      renderStyleChips();
    });
  });
}

function renderQuickThemes() {
  const box = el('quickThemes');
  box.innerHTML = '<span>试试</span>' + QUICK_THEMES.map(
    (t) => `<button type="button" data-theme="${esc(t)}">${esc(t.slice(0, 12))}…</button>`
  ).join('');
  box.querySelectorAll('button').forEach((b) => {
    b.addEventListener('click', () => {
      el('themeInput').value = b.dataset.theme;
      el('themeInput').focus();
    });
  });
}

/* ------------------------------------------------------------------ 事件 */

function bindEvents() {
  el('btnGenerate').addEventListener('click', generate);
  el('btnDemo').addEventListener('click', () => loadDemo(0));
  el('btnSettings').addEventListener('click', () => openSettings());
  el('btnSaveCfg').addEventListener('click', saveConfig);
  el('btnTest').addEventListener('click', testConnection);

  document.querySelectorAll('[data-close]').forEach((b) => {
    b.addEventListener('click', (e) => e.target.closest('.modal').hidden = true);
  });
  document.querySelectorAll('.modal').forEach((m) => {
    m.addEventListener('click', (e) => { if (e.target === m) m.hidden = true; });
  });

  el('themeInput').addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') generate();
  });

  el('cardToggle').addEventListener('change', (e) => { state.withCards = e.target.checked; });

  el('stage').addEventListener('click', onStageClick);
}

/* ------------------------------------------------------------------ 设置 */

function openSettings() {
  el('testResult').textContent = '';
  el('settingsModal').hidden = false;
  el('cfgBaseUrl').focus();
}

async function saveConfig() {
  try {
    const data = await api('/api/config', {
      baseUrl: el('cfgBaseUrl').value.trim(),
      apiKey: el('cfgApiKey').value.trim(),
      chatModel: el('cfgChatModel').value.trim(),
      imageModel: el('cfgImageModel').value.trim(),
    });
    state.cfg.hasKey = data.hasKey;
    updateModeBadge();
    el('settingsModal').hidden = true;
    el('cfgApiKey').value = '';
    toast(data.hasKey ? '已接入模型，可以真跑了' : '配置已保存，但还缺 API Key');
  } catch (e) {
    toast(e.message);
  }
}

async function testConnection() {
  const box = el('testResult');
  box.className = 'test-result';
  box.textContent = '测试中…';
  await api('/api/config', {
    baseUrl: el('cfgBaseUrl').value.trim(),
    apiKey: el('cfgApiKey').value.trim(),
    chatModel: el('cfgChatModel').value.trim(),
    imageModel: el('cfgImageModel').value.trim(),
  }).catch(() => {});
  try {
    const r = await api('/api/test', {});
    box.className = 'test-result ok';
    box.textContent = '连通正常，模型回复：' + (r.reply || '就绪');
    state.cfg.hasKey = true;
    updateModeBadge();
  } catch (e) {
    box.className = 'test-result err';
    box.textContent = '失败：' + e.message;
  }
}

/* ------------------------------------------------------------------ 生成 */

async function generate() {
  if (state.busy) return;
  const theme = el('themeInput').value.trim();
  if (!theme) {
    toast('先写一个主题，一句话就行');
    el('themeInput').focus();
    return;
  }
  if (!state.cfg.hasKey) {
    openSettings();
    toast('还没接入模型。没 Key 的话，也可以载入内置演示短故事。');
    return;
  }

  state.busy = true;
  state.compare = false;
  const btn = el('btnGenerate');
  btn.disabled = true;
  btn.querySelector('.spinner').hidden = false;
  const setText = (t) => { btn.querySelector('.btn-text').textContent = t; };

  try {
    setText('编排分镜…');
    const plan = await api('/api/plan', {
      theme,
      style: state.style,
      withCards: state.withCards,
    });
    state.story = plan.story;
    state.theme = theme;
    state.story.panels.forEach((p) => { p._state = 'idle'; });
    render();

    for (let i = 0; i < state.story.panels.length; i++) {
      setText('绘制第 ' + (i + 1) + ' 格…');
      await drawPanel(state.story, i);
    }
    setText('生成分镜');
    toast('四格成稿。可以点下方分支，继续往下写。');
  } catch (e) {
    toast('生成失败：' + e.message, 6000);
    setText('生成分镜');
  } finally {
    state.busy = false;
    btn.disabled = false;
    btn.querySelector('.spinner').hidden = true;
  }
}

async function drawPanel(story, idx) {
  const panel = story.panels[idx];
  if (!panel) return;
  panel._state = 'drawing';
  updatePanelMedia(story, idx);
  try {
    const body = { story, panel, prompt: panel.imagePrompt };
    // 第 1 格是定妆照，后续格拿它做视觉锚点（关闭设定卡时不做锚定）
    if (story.withCards && idx > 0 && story.panels[0] && story.panels[0].image) {
      body.refUrl = story.panels[0].image;
    }
    const r = await api('/api/draw', body);
    panel.image = r.url;
    panel._anchored = !!r.anchored;
    panel._state = 'idle';
  } catch (e) {
    panel._state = 'error';
    panel._error = e.message;
    toast('第 ' + (idx + 1) + ' 格绘制失败：' + e.message, 6000);
  }
  updatePanelMedia(story, idx);
}

/* ------------------------------------------------------------------ 渲染 */

function render() {
  const stage = el('stage');
  const story = state.story;
  if (!story) {
    stage.innerHTML = emptyStateHTML();
    document.body.classList.remove('comparing');
    bindEmpty();
    renderRail(null);
    return;
  }

  const demoCase = state.demo[state.caseIndex];
  const canCompare = !!(demoCase && demoCase.withoutCards && demoCase.withCards);
  const isDemo = story._demo === true;

  let html = storyHeadHTML(story, { canCompare, isDemo });

  if (state.compare && canCompare) {
    html += `<div class="compare-grid">
      ${compareColumn(demoCase.withCards, true)}
      ${compareColumn(demoCase.withoutCards, false)}
    </div>`;
  } else {
    html += `<div class="panels">${story.panels.map((p, i) => panelHTML(story, p, i)).join('')}</div>`;
    html += branchesHTML(story);
    if (story._branchDone) html += branchResultHTML(story);
  }

  stage.innerHTML = html;
  document.body.classList.toggle('comparing', state.compare && canCompare);
  renderRail(state.compare && canCompare ? demoCase.withCards : story);
}

function emptyStateHTML() {
  return `<div class="empty" id="emptyState">
    <div class="empty-frame">
      <div class="empty-grid"><span></span><span></span><span></span><span></span></div>
      <p>四个格子，等你填。</p>
      <small>没有 API Key？点右上角「接入模型」，或者直接看内置的两个短故事。</small>
      <button class="line-btn" id="btnDemo2" type="button">载入演示短故事</button>
    </div>
  </div>`;
}

function bindEmpty() {
  const b = el('btnDemo2');
  if (b) b.addEventListener('click', () => loadDemo(0));
}

function storyHeadHTML(story, opts = {}) {
  const tools = [];
  tools.push('<button class="mini-btn" data-act="prompt-all" type="button">查看提示词</button>');
  tools.push('<button class="mini-btn" data-act="export" type="button">导出 JSON</button>');
  if (opts.canCompare) {
    tools.push(`<button class="mini-btn" data-act="compare" type="button">${state.compare ? '退出对比' : '对比：有 / 无设定卡'}</button>`);
  }
  if (state.demo.length > 1 && opts.isDemo) {
    tools.push(`<button class="mini-btn" data-act="next-demo" type="button">换一个短故事</button>`);
  }
  return `<div class="story-head">
    <p class="kicker">${story.withCards ? '角色设定卡已锁定' : '对照组 · 无设定卡'} · ${styleLabel(story.style)}</p>
    <h2>${esc(story.title)}</h2>
    <p class="logline">${esc(story.logline || '')}</p>
    <div class="story-tools">${tools.join('')}</div>
  </div>`;
}

function bubbleStyle(i) {
  const pos = [
    'top:12px;left:12px;',
    'bottom:30px;right:12px;',
    'bottom:30px;left:12px;',
  ];
  return pos[i % pos.length];
}

function cleanField(v) {
  const s = String(v || '').trim();
  return /^(none|no clothes|n\/a|-)$/i.test(s) ? '' : s;
}

function panelHTML(story, panel, i, compact) {
  const drawing = panel._state === 'drawing';
  const err = panel._state === 'error';
  let media = '';
  if (panel.image) {
    media = `<img src="${esc(panel.image)}" alt="第 ${i + 1} 格" loading="lazy">`;
  } else if (drawing) {
    media = `<div class="panel-skeleton">正在绘制第 ${i + 1} 格<br><small>角色锁已注入提示词</small></div>`;
  } else if (err) {
    media = `<div class="panel-skeleton" style="animation:none;background:#f3e2dc">
      <div>绘制失败<br><small>${esc(panel._error || '')}</small><br>
      <button class="mini-btn" data-act="retry" data-idx="${i}" style="margin-top:8px">重试本格</button></div></div>`;
  } else {
    media = `<div class="panel-skeleton">待绘制</div>`;
  }

  const bubbles = (panel.dialogue || []).map((d, k) => {
    const type = d.bubble || 'speech';
    const cls = 'bubble' + (type !== 'speech' ? ' ' + type : '');
    return `<div class="${cls}" style="${bubbleStyle(k)}">
      ${d.bubble !== 'narration' && d.speaker ? `<span class="sp">${esc(d.speaker)}</span>` : ''}
      ${esc(d.text)}
    </div>`;
  }).join('');

  const sfx = panel.sfx ? `<div class="sfx">${esc(panel.sfx)}</div>` : '';

  return `<figure class="panel" data-idx="${i}">
    <div class="panel-media">
      <span class="panel-index">${String(panel.index || i + 1).padStart(2, '0')}</span>
      ${panel._anchored ? '<span class="anchor-tag">锚定 p1</span>' : ''}
      ${media}${bubbles}${sfx}
    </div>
    ${compact ? '' : `<figcaption class="panel-foot">
      <span class="cam">${esc(panel.camera || panel.beat || '')}</span>
      <button data-act="panel-prompt" data-idx="${i}" type="button">prompt</button>
    </figcaption>`}
  </figure>`;
}

function compareColumn(story, on) {
  return `<div class="compare-col ${on ? 'on' : 'off'}">
    <header><span>${on ? '开启角色设定卡' : '关闭角色设定卡'}</span><span>对白相同 · 只看人物</span></header>
    <div class="panels">${story.panels.map((p, i) => panelHTML(story, p, i, true)).join('')}</div>
  </div>`;
}

function branchesHTML(story) {
  const branches = story.branches || [];
  if (!branches.length) return '';
  const done = !!story._branchDone;
  return `<section class="branches">
    <h3>第 4 格停在这里，你想怎么走？</h3>
    <p>分支会带着「角色设定卡 + 滚动剧情摘要」继续写两格，人物不会突然换脸。</p>
    <div class="branch-list">
      ${branches.map((b, i) => {
        const noArt = story._demo && !(b.panels && b.panels.length);
        const off = done || noArt;
        const note = noArt ? '（演示数据未预生成，接上模型后由 LLM 现写）' : (b.intent || '');
        return `<button class="branch-card" data-act="branch" data-bi="${i}" type="button" ${off ? 'disabled' : ''}>
          ${esc(b.label)}
          <span class="intent">${esc(note)}</span>
        </button>`;
      }).join('')}
    </div>
  </section>`;
}

function branchResultHTML(story) {
  const b = story._branchDone;
  return `<section class="branch-result">
    <div class="branch-result-head"><span class="dot"></span>你选了：${esc(b.label)}${b.ending ? ' · ' + esc(b.ending) : ''}</div>
    <div class="panels">${(b.panels || []).map((p, i) => panelHTML(story, p, i, false)).join('')}</div>
  </section>`;
}

/* ------------------------------------------------------------------ 侧栏 */

function renderRail(story) {
  const summary = el('summaryBox');
  const list = el('cardList');
  const count = el('cardCount');

  if (!story) {
    summary.textContent = '尚未生成。摘要会在每格确定后累积，续写分支时作为唯一长期上下文注入。';
    list.innerHTML = '<p class="hint">开启设定卡后，角色的面部、发型、服装、色板会被冻结成英文描述，逐字复用到每一格。</p>';
    count.textContent = '0';
    el('metaMode').textContent = '—';
    el('metaStyle').textContent = '—';
    el('metaPanels').textContent = '—';
    return;
  }

  summary.textContent = story.summary || '（暂无摘要）';
  count.textContent = String((story.characters || []).length);
  el('metaStyle').textContent = styleLabel(story.style);
  el('metaPanels').textContent = (story.panels || []).length + ' 格';
  el('metaMode').textContent = story._demo ? '离线演示' : '在线生成';

  const chars = story.characters || [];
  if (!chars.length) {
    list.innerHTML = '<p class="hint">本组实验关闭了设定卡。可以看到角色外观由每一格的文字各自决定，跨格不一致的风险明显上升。</p>';
    return;
  }
  list.innerHTML = chars.map((c) => {
    const palette = (c.palette || '').split(/[,，、]/).map((x) => x.trim()).filter(Boolean);
    const swatches = palette.map((p) => `<i style="background:${colorOf(p)}" title="${esc(p)}"></i>`).join('');
    return `<div class="char-card">
      <div class="name">${esc(c.name)}<small>${esc(c.role || '')}</small></div>
      <div class="desc">${esc([c.age, c.hair, c.outfit].map(cleanField).filter(Boolean).join(' · '))}</div>
      <div class="swatches">${swatches}</div>
      <div class="lockline">${esc(c.lock || '')}</div>
    </div>`;
  }).join('');
}

const COLOR_MAP = {
  mustard: '#d8a72b', yellow: '#e0b52c', black: '#191712', ink: '#191712', cream: '#f0e4c8',
  ginger: '#d97a33', orange: '#d97a33', brass: '#b08d3f', charcoal: '#4a4a48', steel: '#9aa0a3',
  green: '#4d7a5f', rust: '#a7512c', white: '#f2efe6', bone: '#eae3d2', blue: '#2c5f8a',
  cobalt: '#2b4f9e', grey: '#8d8d88', gray: '#8d8d88', red: '#b03a2e', teal: '#2b6b70',
  magenta: '#b8336a', cyan: '#2e8f9b', purple: '#6b4a8a', brown: '#7a5233', navy: '#2a3550',
};

function colorOf(name) {
  const key = String(name).toLowerCase();
  for (const k of Object.keys(COLOR_MAP)) {
    if (key.includes(k)) return COLOR_MAP[k];
  }
  let h = 0;
  for (let i = 0; i < key.length; i++) h = (h * 31 + key.charCodeAt(i)) % 360;
  return `hsl(${h} 34% 52%)`;
}

/* ------------------------------------------------------------------ 面板局部刷新 */

function updatePanelMedia(story, idx) {
  const figs = document.querySelectorAll('.panel[data-idx="' + idx + '"]');
  figs.forEach((fig) => {
    const old = fig.querySelector('.panel-media');
    const tmp = document.createElement('div');
    tmp.innerHTML = panelHTML(story, story.panels[idx], idx);
    const fresh = tmp.firstElementChild.querySelector('.panel-media');
    if (fresh) old.replaceWith(fresh);
  });
}

/* ------------------------------------------------------------------ 操作 */

function onStageClick(e) {
  const btn = e.target.closest('[data-act]');
  if (!btn) return;
  const act = btn.dataset.act;

  if (act === 'panel-prompt') {
    const p = state.story.panels[Number(btn.dataset.idx)];
    showPrompt(p.title || ('第 ' + (Number(btn.dataset.idx) + 1) + ' 格'), p.imagePrompt);
  } else if (act === 'prompt-all') {
    const text = state.story.panels
      .map((p) => '【第 ' + p.index + ' 格】\n' + (p.imagePrompt || ''))
      .join('\n\n');
    showPrompt('全部 ' + state.story.panels.length + ' 格', text);
  } else if (act === 'export') {
    exportJSON();
  } else if (act === 'compare') {
    state.compare = !state.compare;
    render();
  } else if (act === 'next-demo') {
    loadDemo((state.caseIndex + 1) % Math.max(1, state.demo.length));
  } else if (act === 'retry') {
    const i = Number(btn.dataset.idx);
    drawPanel(state.story, i);
  } else if (act === 'branch') {
    pickBranch(Number(btn.dataset.bi));
  }
}

function showPrompt(title, text) {
  el('promptText').textContent = '// ' + title + '\n\n' + (text || '（空）');
  el('promptModal').hidden = false;
}

function exportJSON() {
  const data = JSON.stringify(state.story, null, 2);
  const blob = new Blob([data], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = (state.story.title || 'storycanvas') + '.json';
  a.click();
  URL.revokeObjectURL(a.href);
  toast('已导出分镜 JSON');
}

/* ------------------------------------------------------------------ 分支 */

async function pickBranch(bi) {
  const story = state.story;
  if (!story || story._branchDone) return;
  const branch = story.branches[bi];
  if (!branch) return;

  if (story._demo) {
    // 演示数据里已备好续写结果
    if (!branch.panels || !branch.panels.length) {
      toast('这条分支在演示数据里没有预生成，换另一条看看');
      return;
    }
    story._branchDone = branch;
    render();
    document.querySelector('.branch-result')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    return;
  }

  toast('正在续写这条分支…');
  try {
    const r = await api('/api/branch', { story, branch });
    const panels = (r.panels || []).map((p, i) => Object.assign(p, { _state: 'idle', image: null }));
    story._branchDone = { label: branch.label, ending: r.ending, panels };
    render();
    for (let i = 0; i < panels.length; i++) {
      await drawPanelInBranch(story._branchDone, i);
    }
  } catch (e) {
    toast('续写失败：' + e.message, 6000);
  }
}

async function drawPanelInBranch(done, idx) {
  const panel = done.panels[idx];
  panel._state = 'drawing';
  refreshBranchPanel(idx);
  try {
    const body = { story: state.story, panel };
    const anchor = state.story.panels[0];
    if (state.story.withCards && anchor && anchor.image) body.refUrl = anchor.image;
    const r = await api('/api/draw', body);
    panel.image = r.url;
    panel._anchored = !!r.anchored;
    panel._state = 'idle';
  } catch (e) {
    panel._state = 'error';
    panel._error = e.message;
  }
  refreshBranchPanel(idx);
}

function refreshBranchPanel(idx) {
  const box = document.querySelector('.branch-result .panels');
  if (!box) return;
  const fig = box.children[idx];
  if (!fig) return;
  const tmp = document.createElement('div');
  tmp.innerHTML = panelHTML(state.story, state.story._branchDone.panels[idx], idx);
  fig.replaceWith(tmp.firstElementChild);
}

/* ------------------------------------------------------------------ 演示 */

function loadDemo(index, opts = {}) {
  if (!state.demo.length) {
    toast('演示数据缺失：请先运行 tools/build_demo.py');
    return;
  }
  state.caseIndex = index % state.demo.length;
  const c = state.demo[state.caseIndex];
  const story = JSON.parse(JSON.stringify(c.withCards));
  story._demo = true;
  state.story = story;
  state.compare = false;
  el('themeInput').value = story.theme || '';
  state.style = story.style || 'japanese';
  state.withCards = true;
  el('cardToggle').checked = true;
  renderStyleChips();
  render();
  if (!opts.silent) el('stage').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

window.addEventListener('DOMContentLoaded', init);
