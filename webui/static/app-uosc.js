/* 「uosc 界面」视图（#/uosc），取代 expert.html 的 uosc 分区。
 * ============================================================================
 * uosc.conf 是另一个文件（script-opts/uosc.conf），所以有自己的底栏和保存：
 * /api/uosc/save 只改动过的键，注释和不认识的键原样留着，写前备份。
 * 设计：docs/engineering/goal-first-ui.md「Full rebuild」。
 */
(function () {
  'use strict';
  const A = window.APPX;
  const { S, L, Ln } = A;
  const X = { data: null, gid: '', edits: {}, diff: null };

  async function load() {
    const r = await API.get('/api/uosc?target=' + encodeURIComponent(S.target));
    X.data = r || { ok: false };
    X.edits = {}; X.diff = null;
    const groups = X.data.groups || [];
    if (!groups.some((g) => g.id === X.gid)) X.gid = (groups.find((g) => g.count) || groups[0] || {}).id || '';
  }

  const val = (row) => (Object.prototype.hasOwnProperty.call(X.edits, row.key) ? X.edits[row.key] : row.value);

  function control(row) {
    const id = 'uo-' + row.key, v = val(row);
    if (!row.known) return '<code data-no-i18n>' + esc(row.value) + '</code>';
    if (row.type === 'bool') {
      return '<span class="seg">' + ['yes', 'no'].map((x) => '<button type="button" data-act="uo-set" data-arg="' + esc(row.key + '=' + x) + '" aria-pressed="' +
        (v === x) + '">' + esc(L(x === 'yes' ? 'uo.on' : 'uo.off')) + '</button>').join('') + '</span>';
    }
    if (row.type === 'enum') {
      return '<select id="' + esc(id) + '" data-uk="' + esc(row.key) + '">' + (row.choices || []).map((c) =>
        '<option' + (c === v ? ' selected' : '') + '>' + esc(c) + '</option>').join('') + '</select>';
    }
    return '<input id="' + esc(id) + '" data-uk="' + esc(row.key) + '"' + (row.type === 'number' ? ' type="number" step="any"' : '') +
      ' value="' + esc(v) + '" spellcheck="false">';
  }

  function render() {
    const d = X.data;
    if (!d) return A.backLink() + '<p class="lede">' + esc(L('loading')) + '</p>';
    const head = A.backLink() + '<h1>' + esc(L('uo.h1')) + '</h1><p class="lede">' + esc(L('uo.sub')) + '</p>';
    if (!d.ok) {
      return head + '<div class="list"><div class="empty">' + esc(d.detail || L('error')) + '<br>' + esc(d.hint || '') + '</div></div>' +
        (d.exists === false ? '<div class="row-label"><button type="button" class="btn primary" data-act="uo-create">' + esc(L('uo.create')) + '</button></div>' : '');
    }
    const rows = (d.rows || []).filter((r) => r.kind === 'kv' && r.group === X.gid);
    const g = (d.groups || []).find((x) => x.id === X.gid) || {};
    const row = (r) => {
      const changed = Object.prototype.hasOwnProperty.call(X.edits, r.key) && X.edits[r.key] !== r.value;
      return '<div class="opt-row' + (changed ? ' changed' : '') + '"><div class="txt"><b><code data-no-i18n>' + esc(r.key) + '</code></b><span>' +
        esc(r.desc || L('uo.unknown')) + '</span>' + (r.known ? '<span class="muted">' + esc(L('uo.default', { v: r.default || '—' })) + '</span>' : '') +
        '</div><label class="sr" for="uo-' + esc(r.key) + '">' + esc(r.key) + '</label>' + control(r) + '</div>';
    };
    return head + '<p class="muted" data-no-i18n>' + esc(d.path) + '</p>' +
      (d.warnings || []).map((w) => '<p class="muted">' + esc(w) + '</p>').join('') +
      '<div class="chips">' + (d.groups || []).filter((x) => x.count || x.id !== 'unknown').map((x) =>
        '<button type="button" data-act="uo-group" data-arg="' + esc(x.id) + '" aria-pressed="' + (x.id === X.gid) + '">' + esc(x.label || x.name) +
        (x.count ? ' <b>' + x.count + '</b>' : '') + '</button>').join('') + '</div>' +
      '<p class="muted">' + esc(g.desc || '') + '</p>' +
      '<div class="list">' + (rows.length ? rows.map(row).join('') : '<div class="empty">' + esc(L('uo.none')) + '</div>') + '</div>' +
      (X.diff ? '<div class="sec-title">' + esc(L('uo.diffH')) + '</div><div class="code" data-no-i18n>' + X.diff.map((c) =>
        '<span class="del">- ' + esc(c.key + '=' + (c.from || '')) + '</span>\n<span class="add">+ ' + esc(c.key + '=' + c.to) + '</span>').join('\n') + '</div>' : '');
  }

  const dirty = () => Object.keys(X.edits).filter((k) => {
    const r = (X.data.rows || []).find((x) => x.key === k);
    return !r || X.edits[k] !== r.value;
  });

  function foot() {
    const n = dirty().length;
    return '<span' + (n ? '' : ' class="muted"') + '>' + esc(n ? Ln('changes', n) : L('noChanges')) + '</span><span class="grow"></span>' +
      '<button type="button" class="btn outline" data-act="uo-diff"' + (n ? '' : ' disabled') + '>' + esc(L('uo.preview')) + '</button>' +
      '<button type="button" class="btn primary" data-act="uo-save"' + (n ? '' : ' disabled') + '>' + esc(L('save')) + '</button>';
  }

  function values() { const v = {}; dirty().forEach((k) => { v[k] = X.edits[k]; }); return v; }

  A.view('uosc', {
    load, render, foot, cls: 'page narrow wide',
    tool: { label: 'uo.tile', icon: '<rect x="3" y="15" width="18" height="5" rx="1.5"/><path d="M7 17.5h6"/><circle cx="13" cy="17.5" r="1.6"/><path d="M6 4h12v7H6z"/>' },
    acts: {
      'uo-group'(id) { X.gid = id; A.render(); },
      'uo-set'(arg) { const i = arg.indexOf('='); X.edits[arg.slice(0, i)] = arg.slice(i + 1); X.diff = null; A.render(); },
      async 'uo-diff'() {
        const r = await API.post('/api/uosc/save', { path: X.data.path, target: S.target, values: values(), dry_run: true });
        if (!r || !r.ok) { A.toast((r && r.detail) || L('error'), { err: true }); return; }
        X.diff = r.changes || []; A.render();
      },
      async 'uo-save'() {
        const r = await API.post('/api/uosc/save', { path: X.data.path, target: S.target, values: values() });
        if (!r || !r.ok) { A.toast((r && r.detail) || L('error'), { err: true }); return; }
        await load(); A.render(); A.toast(L('uo.saved'));
      },
      async 'uo-create'() {
        const r = await API.post('/api/uosc/save', { path: X.data.path, target: S.target, values: {}, create: true });
        if (!r || !r.ok) { A.toast((r && r.detail) || L('error'), { err: true }); return; }
        await load(); A.render(); A.toast(L('uo.created'));
      }
    }
  });

  // 文本 / 数字 / 下拉：改了就记下，底栏跟着刷新（不整页重画，免得输入框丢焦点）
  const onEdit = (e) => {
    const k = e.target.dataset && e.target.dataset.uk;
    if (!k || S.view !== 'uosc') return;
    X.edits[k] = e.target.value; X.diff = null;
    const row = e.target.closest('.opt-row');
    const r = (X.data.rows || []).find((x) => x.key === k);
    if (row && r) row.classList.toggle('changed', e.target.value !== r.value);
    A.renderFoot();
  };
  document.addEventListener('input', onEdit);
  document.addEventListener('change', onEdit);

  window.addEventListener('beforeunload', (e) => { if (X.data && X.data.ok && dirty().length) { e.preventDefault(); e.returnValue = ''; } });
})();
