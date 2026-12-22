/* 「以文本方式编辑」视图（#/raw），取代 hell.html。
 * ============================================================================
 * 读进来是什么，保存下去就是什么：不解析、不合并、不检查。唯一的保险是写前备份
 * （/api/raw/save）。保存前要再点一次确认，代替旧页的「我确认」勾选框。
 * 参数补全照搬 hell.html 的判据（键名按前缀、`key=` 之后按库里的真值），数据走 /api/db/options。
 * 设计：docs/engineering/goal-first-ui.md「Full rebuild」。
 */
(function () {
  'use strict';
  const A = window.APPX;
  const { S, L, Ln } = A;
  const X = { files: [], path: '', text: '', orig: '', ask: false };
  A.rawDraft = () => (X.path ? X.text : '');          // #/report 的「检查这段文本」用

  async function load() {
    const c = await API.catalog(S.target);
    X.files = (c && c.configs) || [];
    if (!X.files.some((f) => f.path === X.path)) X.path = (X.files[0] || {}).path || '';
    if (X.path && X.text === X.orig) await open(X.path);
  }

  async function open(path) {
    const r = await API.get('/api/raw?path=' + encodeURIComponent(path) + '&target=' + encodeURIComponent(S.target));
    if (!r || !r.ok) { A.toast((r && r.detail) || L('error'), { err: true }); return false; }
    X.path = r.path; X.text = X.orig = r.text; X.ask = false;
    return true;
  }

  const dirty = () => X.text !== X.orig;
  const size = () => L(X.text.indexOf('\t') >= 0 ? 'raw.sizeTab' : 'raw.size', { lines: X.text.split('\n').length, chars: X.text.length });

  function render() {
    const head = A.backLink() + '<h1>' + esc(L('raw.h1')) + '</h1><p class="lede">' + esc(L('raw.sub')) + '</p>';
    if (!X.files.length) return head + '<div class="list"><div class="empty">' + esc(L('raw.noFiles')) + '</div></div>';
    return head + '<div class="row-label"><label for="rawFile">' + esc(L('raw.file')) + '</label><select id="rawFile">' +
      X.files.map((f) => '<option value="' + esc(f.path) + '"' + (f.path === X.path ? ' selected' : '') + '>' + esc(f.name) + '</option>').join('') +
      '</select><span class="grow"></span><span class="muted" id="rawSize">' + esc(size()) + '</span></div>' +
      '<label class="sr" for="rawBox">' + esc(L('raw.h1')) + '</label><textarea id="rawBox" class="raw-box" spellcheck="false">' + esc(X.text) + '</textarea>' +
      '<div class="row-label"><button type="button" class="btn outline" data-act="raw-copy">' + esc(L('raw.copy')) + '</button>' +
      '<button type="button" class="btn outline" data-act="raw-dl">' + esc(L('raw.download')) + '</button>' +
      '<button type="button" class="btn outline" data-act="raw-check">' + esc(L('raw.check')) + '</button>' +
      (dirty() ? '<button type="button" class="ghost" data-act="raw-revert">' + esc(L('raw.revert')) + '</button>' : '') + '</div>';
  }

  function foot() {
    if (X.ask) {
      return '<b>' + esc(L('raw.ask')) + '</b><span class="grow"></span><button type="button" class="btn outline" data-act="raw-no">' + esc(L('cancel')) +
        '</button><button type="button" class="btn primary" data-act="raw-yes">' + esc(L('raw.write')) + '</button>';
    }
    return (dirty() ? '<span class="pending-dot"></span><b>' + esc(L('raw.dirty')) + '</b>' : '<span class="muted">' + esc(L('noChanges')) + '</span>') +
      '<span class="grow"></span><button type="button" class="btn primary" data-act="raw-save"' + (dirty() ? '' : ' disabled') + '>' + esc(L('save')) + '</button>';
  }

  A.view('raw', {
    load, render, foot, cls: 'page',
    acts: {
      'raw-save'() { X.ask = true; A.renderFoot(); },
      'raw-no'() { X.ask = false; A.renderFoot(); },
      async 'raw-yes'() {
        const r = await API.post('/api/raw/save', { path: X.path, text: X.text, target: S.target });
        if (!r || !r.ok) { A.toast((r && r.detail) || L('error'), { err: true }); return; }
        X.orig = X.text; X.ask = false;
        await A.loadConf();                       // 其它视图看到的是刚写下去的文件
        A.render(); A.toast(L('raw.saved'));
      },
      'raw-revert'() { X.text = X.orig; X.ask = false; A.render(); },
      async 'raw-copy'() {
        try { await navigator.clipboard.writeText(X.text); A.toast(L('raw.copied')); } catch (e) { A.toast(L('raw.copyFail'), { err: true }); }
      },
      'raw-dl'() {
        const a = document.createElement('a');
        a.href = URL.createObjectURL(new Blob([X.text], { type: 'text/plain' }));
        a.download = (X.files.find((f) => f.path === X.path) || {}).name || 'mpv.conf';
        a.click();
      },
      'raw-check'() { location.hash = '#/report/draft'; }
    }
  });

  document.addEventListener('change', async (e) => {
    if (e.target.id !== 'rawFile') return;
    // 不用 confirm()：Tauri 外壳里原生弹窗不可靠
    if (dirty()) { e.target.value = X.path; A.toast(L('raw.leave'), { err: true }); return; }
    if (await open(e.target.value)) A.render();
  });
  document.addEventListener('input', (e) => {
    if (e.target.id !== 'rawBox') return;
    const was = dirty();
    X.text = e.target.value; X.ask = false;
    const s = document.getElementById('rawSize');
    if (s) s.textContent = size();
    if (was !== dirty()) A.renderFoot();
    if (!ac.mute) ac.schedule();
  });
  window.addEventListener('beforeunload', (e) => { if (dirty()) { e.preventDefault(); e.returnValue = ''; } });

  /* ---------------- 参数补全（判据与 hell.html 相同） ---------------- */
  const ac = { pop: null, list: [], ctx: null, active: -1, timer: 0, seq: 0, mute: false, canvas: null };
  const box = () => document.getElementById('rawBox');

  ac.close = function () {
    if (ac.timer) { clearTimeout(ac.timer); ac.timer = 0; }
    if (ac.pop) { ac.pop.remove(); ac.pop = null; }
    ac.list = []; ac.ctx = null; ac.active = -1;
  };

  function context(b) {
    const head = b.value.slice(0, b.selectionStart);
    const s = head.slice(head.lastIndexOf('\n') + 1).replace(/^[ \t]+/, '');
    if (!s || s[0] === '#' || s[0] === ';' || s[0] === '[') return null;
    const eq = s.indexOf('=');
    if (eq < 0) {
      const token = (/[A-Za-z0-9_-]+$/.exec(s) || [''])[0];
      if (!token || !/^[A-Za-z]/.test(token)) return null;
      return { mode: 'key', token, start: b.selectionStart - token.length, end: b.selectionStart };
    }
    const key = s.slice(0, eq).trim().replace(/^--/, '');
    const token = s.slice(eq + 1).trim();
    if (!key || /\s/.test(key) || !token) return null;
    return { mode: 'value', key, token, start: b.selectionStart - token.length, end: b.selectionStart };
  }

  async function candidates(ctx) {
    const r = await API.dbOptions({ q: ctx.mode === 'key' ? ctx.token : ctx.key, limit: ctx.mode === 'key' ? 40 : 6 });
    if (!r || r.ok === false || !Array.isArray(r.items)) return [];
    const t = ctx.token.toLowerCase();
    if (ctx.mode === 'key') {
      const pref = r.items.filter((x) => String(x.key || '').toLowerCase().startsWith(t));
      return pref.concat(r.items.filter((x) => pref.indexOf(x) < 0)).slice(0, 12)
        .map((x) => ({ value: String(x.key || ''), desc: String(x.desc || '').replace(/\s+/g, ' ').slice(0, 80) }));
    }
    const hit = r.items.filter((x) => x.key === ctx.key)[0];
    if (!hit) return [];
    return ((hit.options && hit.options.length) ? hit.options : (hit.values || [])).map(String)
      .filter((v) => v.toLowerCase().startsWith(t)).slice(0, 12).map((v) => ({ value: v, desc: '' }));
  }

  function caret(b) {
    const cs = getComputedStyle(b);
    const lh = parseFloat(cs.lineHeight) || (parseFloat(cs.fontSize) || 13) * 1.2;
    const head = b.value.slice(0, b.selectionStart);
    const c = ac.canvas || (ac.canvas = document.createElement('canvas').getContext('2d'));
    c.font = cs.font;
    const w = c.measureText(head.slice(head.lastIndexOf('\n') + 1).replace(/\t/g, '    ')).width;
    const r = b.getBoundingClientRect();
    return { x: r.left + (parseFloat(cs.paddingLeft) || 0) - b.scrollLeft + Math.min(w, Math.max(0, b.clientWidth - 24)),
      y: r.top + (parseFloat(cs.paddingTop) || 0) - b.scrollTop + ((head.match(/\n/g) || []).length + 1) * lh + 4 };
  }

  function show(ctx, list) {
    ac.ctx = ctx; ac.list = list; ac.active = -1;
    if (!ac.pop) {
      ac.pop = document.createElement('div');
      ac.pop.className = 'ac-pop';
      ac.pop.setAttribute('role', 'listbox');
      ac.pop.addEventListener('mousedown', (ev) => ev.preventDefault());   // 别让文本框先失焦
      document.body.appendChild(ac.pop);
    }
    ac.pop.textContent = '';
    list.forEach((it, i) => {
      const row = document.createElement('div');
      row.className = 'ac-item'; row.setAttribute('role', 'option');
      const code = document.createElement('code'); code.textContent = it.value; row.appendChild(code);
      if (it.desc) { const d = document.createElement('span'); d.className = 'ac-desc'; d.textContent = it.desc; row.appendChild(d); }
      row.addEventListener('click', () => accept(i));
      ac.pop.appendChild(row);
    });
    const b = box(), pt = caret(b);
    const w = Math.min(360, Math.max(210, Math.round(b.clientWidth / 2))), h = Math.min(ac.pop.scrollHeight, 230);
    let y = pt.y;
    if (y + h > window.innerHeight - 8) y = Math.max(8, pt.y - h - 22);
    Object.assign(ac.pop.style, { width: w + 'px', left: Math.max(6, Math.min(pt.x, window.innerWidth - w - 8)) + 'px', top: y + 'px' });
  }

  function highlight(i) {
    const rows = ac.pop ? ac.pop.querySelectorAll('.ac-item') : [];
    if (!rows.length) return;
    ac.active = Math.max(0, Math.min(i, rows.length - 1));
    rows.forEach((r, n) => r.classList.toggle('active', n === ac.active));
    rows[ac.active].scrollIntoView({ block: 'nearest' });
  }

  function accept(i) {
    const it = ac.list[i], ctx = ac.ctx, b = box();
    if (!it || !ctx || !b) return;
    b.setRangeText(it.value, ctx.start, ctx.end, 'end');   // 只换光标处那段，保住撤销栈
    ac.close();
    ac.mute = true;
    try { b.dispatchEvent(new Event('input', { bubbles: true })); } finally { ac.mute = false; }
    b.focus();
  }

  ac.schedule = function () {
    if (ac.timer) clearTimeout(ac.timer);
    ac.timer = setTimeout(async () => {
      ac.timer = 0;
      const b = box(), ctx = b && context(b);
      if (!ctx) { ac.close(); return; }
      const seq = ++ac.seq;
      let list = [];
      try { list = await candidates(ctx); } catch (e) { list = []; }
      if (seq !== ac.seq) return;                          // 后面的按键已经发出新请求
      if (!list.length || document.activeElement !== box()) { ac.close(); return; }
      show(ctx, list);
    }, 120);
  };

  document.addEventListener('keydown', (ev) => {
    if (ev.target.id !== 'rawBox' || !ac.pop) return;
    if (ev.key === 'ArrowDown') { ev.preventDefault(); highlight(ac.active + 1); } else if (ev.key === 'ArrowUp') { ev.preventDefault(); highlight(ac.active - 1); } else if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); ac.close(); } else if (ev.key === 'Tab' || ev.key === 'Enter') { ev.preventDefault(); accept(ac.active < 0 ? 0 : ac.active); }
  }, true);
  document.addEventListener('click', (ev) => { if (ev.target.id === 'rawBox') ac.schedule(); });
  document.addEventListener('focusout', (ev) => { if (ev.target.id === 'rawBox') ac.close(); });
  window.addEventListener('scroll', () => ac.close(), true);
  window.addEventListener('hashchange', () => ac.close());
})();
