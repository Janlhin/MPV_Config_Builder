/* 「完整报告」视图（#/report），取代 analyze.html。
 * ============================================================================
 * 只读：/api/report 出报告。会写盘的只有两个用户主动点的动作，都是先预览、再点一次才写：
 *   · 补注释（/api/annotate）：另存副本，或写回原文件（先备份）
 *   · 合并重复的写入块（/api/config/tidy）
 * 来源：当前 mpv.conf（默认）、目标目录里的其它配置、本机文件（选择或拖进来）、粘贴的文本、
 * 文本编辑器里的草稿（#/report/draft）。
 * 设计：docs/engineering/goal-first-ui.md「Full rebuild」。
 */
(function () {
  'use strict';
  const A = window.APPX;
  const { S, L, Ln } = A;
  const X = { files: [], src: null, r: null, busy: false, an: null, anStyle: 'inline', anMissing: true, anAsk: false, td: null, tdAsk: false };

  async function load(arg) {
    const c = await API.catalog(S.target);
    X.files = (c && c.configs) || [];
    if (X.target !== S.target) { X.target = S.target; X.r = null; X.src = null; }   // 换了文件夹：旧报告作废
    if (arg === 'draft' && A.rawDraft && A.rawDraft()) await run({ text: A.rawDraft(), name: L('rp.draftName') });
    else if (!X.r) {
      const main = X.files.find((f) => f.name.toLowerCase() === 'mpv.conf') || X.files[0];
      if (main) await run({ path: main.path });
    }
  }

  async function run(src) {
    X.src = src; X.busy = true; X.an = null; X.td = null; X.anAsk = X.tdAsk = false;
    const r = await API.post('/api/report', src);
    X.busy = false;
    X.r = r && r.ok ? r : { ok: false, detail: (r && r.detail) || L('error') };
  }

  const kv = (label, value, warn) => '<div class="kv-cell"><span class="muted">' + esc(label) + '</span><b' + (warn ? ' class="warn-text"' : '') + '>' + esc(String(value)) + '</b></div>';
  const fold = (title, body, open) => '<details class="fold"' + (open ? ' open' : '') + '><summary>' + esc(title) + '</summary>' + body + '</details>';

  function source() {
    return '<div class="row-label"><label for="rpFile">' + esc(L('rp.from')) + '</label><select id="rpFile"><option value="">' + esc(L('rp.pick')) + '</option>' +
      X.files.map((f) => '<option value="' + esc(f.path) + '"' + (X.src && X.src.path === f.path ? ' selected' : '') + '>' + esc(f.name) + '</option>').join('') +
      '</select><label class="btn outline" for="rpLocal">' + esc(L('rp.local')) + '</label><input type="file" id="rpLocal" accept=".conf,.txt,.cfg" hidden>' +
      '<span class="muted">' + esc(L('rp.drop')) + '</span></div>' +
      fold(L('rp.paste'), '<label class="sr" for="rpPaste">' + esc(L('rp.paste')) + '</label><textarea id="rpPaste" class="raw-box short" spellcheck="false"></textarea>' +
        '<div class="row-label"><button type="button" class="btn outline" data-act="rp-paste">' + esc(L('rp.checkPaste')) + '</button></div>');
  }

  function report(r) {
    const s = r.source, c = r.counts, sc = r.scores;
    const titles = (r.conflicts || []).map((x) => x.title);
    const own = r.issues.filter(([, m]) => !titles.some((t) => m.indexOf(t) === 0));   // 冲突单独列，别重复
    const errs = r.issues.filter((x) => x[0] === 'error').length, warns = r.issues.filter((x) => x[0] === 'warn').length;
    const health = errs ? L('rp.healthBad') : warns ? L('rp.healthWarn') : L('rp.healthOk');
    const meta = [s.encoding, s.newline, s.bom ? 'BOM' : '', s.lossy ? L('rp.lossy') : '', Ln('rp.lines', s.lines)].filter(Boolean).join(' · ');
    const issue = (lv, title, detail, fix, keys) => '<div class="issue"><span class="tag ' + (lv === 'info' ? 'tip">' + esc(L('check.tip')) : 'problem">' + esc(L(lv === 'error' ? 'rp.error' : 'check.problem'))) +
      '</span><div class="txt"><b>' + esc(title) + '</b>' + (detail ? '<span>' + esc(detail) + '</span>' : '') + (fix ? '<span>' + esc(fix) + '</span>' : '') +
      (keys && keys.length ? '<code data-no-i18n>' + esc(keys.join(' · ')) + '</code>' : '') + '</div></div>';
    const files = (r.chain && r.chain.files) || [], missing = (files[0] && files[0].missing) || [];
    const d = r.detail;
    return '<div id="rpBody"><div class="sec-title">' + esc(health) + '</div><p class="muted" data-no-i18n>' + esc(s.name) + ' · ' + esc(meta) + '</p>' +
      '<div class="kv-grid">' + kv(L('rp.overall'), r.overall + ' / 100 · ' + r.grade) + kv(L('rp.quality'), sc.quality) + kv(L('rp.sharp'), sc.sharp) +
      kv(L('rp.smooth'), sc.smooth) + kv(L('rp.color'), sc.color) + kv(L('rp.load'), sc.load) +
      kv(L('rp.options'), c.options) + kv(L('rp.known'), c.known) + kv(L('rp.unlisted'), c.unlisted) + kv(L('rp.unknown'), c.unknown, c.unknown) +
      kv(L('rp.dups'), c.duplicates, c.duplicates) + kv(L('rp.profShaders'), c.profiles + ' / ' + c.shaders) + '</div>' +
      '<p class="foot-note">' + esc(L('rp.scoreNote')) + '</p>' +
      '<div class="sec-title">' + esc(L('rp.problems')) + '</div><div class="choices">' +
      ((r.conflicts || []).map((x) => issue(x.level, x.title, x.detail, x.fix, x.keys)).join('') + own.map(([lv, m]) => issue(lv, m)).join('') ||
        '<div class="empty">' + esc(L('check.allClear')) + '</div>') + '</div>' +
      (r.suggestions.length ? fold(Ln('rp.suggest', r.suggestions.length), '<ul class="plain">' + r.suggestions.map((x) => '<li>' + esc(x) + '</li>').join('') + '</ul>') : '') +
      (files.length ? '<div class="sec-title">' + esc(L('rp.chain')) + '</div><div class="list">' + files.map((f, i) =>
        '<div class="opt-row"><div class="txt"><b>' + (i + 1) + '. ' + esc(f.name) + '</b><span data-no-i18n>' + esc(f.path) + '</span></div><span class="muted">' +
        esc(Ln('rp.items', f.count) + (f.profiles ? ' · ' + Ln('rp.profiles', f.profiles) : '') + ' · ' + f.encoding) + '</span></div>').join('') + '</div>' +
        (missing.length ? '<p class="warn-text">' + esc(L('rp.missing')) + ' <code data-no-i18n>' + esc(missing.map((m) => m.target).join(', ')) + '</code></p>' : '') +
        '<p class="foot-note">' + esc(L('rp.chainNote')) + '</p>' : '') +
      ((r.profiles || []).length ? '<div class="sec-title">' + esc(Ln('rp.profilesH', r.profiles.length)) + '</div><p class="muted">' + esc(L('rp.profilesSub')) + '</p><div class="list">' +
        r.profiles.map((p) => '<div class="opt-row"><div class="txt"><b data-no-i18n>[' + esc(p.name) + ']' + (p.desc ? ' ' + esc(p.desc) : '') + '</b><span data-no-i18n>' +
          esc((p.keys || []).join(', ') || '—') + (p.cond ? ' · cond: ' + esc(p.cond) : '') + (p.file ? ' · ' + esc(p.file) : '') + '</span></div></div>').join('') + '</div>' : '') +
      '<div class="sec-title">' + esc(L('rp.details')) + '</div>' +
      fold(Ln('rp.knownH', d.known.length), '<div class="code" data-no-i18n>' + (d.known.map((k) => esc(k.key + ' = ' + k.value) + (k.ok ? '' : '  <span class="del">' + esc(L('rp.notPreset')) + '</span>')).join('\n') || '—') + '</div>') +
      (d.unlisted.length ? fold(Ln('rp.unlistedH', d.unlisted.length), '<p class="muted">' + esc(L('rp.unlistedSub')) + '</p><div class="code" data-no-i18n>' + esc(d.unlisted.map(([k, v]) => k + ' = ' + v).join('\n')) + '</div>') : '') +
      (d.unknown.length ? fold(Ln('rp.unknownH', d.unknown.length), '<p class="muted">' + esc(L('rp.unknownSub')) + '</p><div class="code" data-no-i18n>' + esc(d.unknown.map(([k, v, no]) => L('rp.line', { n: no }) + '  ' + k + ' = ' + v).join('\n')) + '</div>') : '') +
      ((d.duplicate_groups || []).length ? fold(Ln('rp.dupH', d.duplicate_groups.length), '<p class="muted">' + esc(L('rp.dupSub')) + '</p><div class="code" data-no-i18n>' + esc(d.duplicate_groups.map((g) => g.key + '  ×' + g.count + '  (' + L('rp.linesAt', { n: g.lines.join(', ') }) + ')').join('\n')) + '</div>') : '') +
      '</div>';
  }

  function tools() {
    const path = X.src && X.src.path;
    const an = X.an, td = X.td;
    const anBody = '<p class="muted">' + esc(L('rp.anSub')) + '</p><div class="row-label"><label for="rpAnStyle">' + esc(L('rp.anStyle')) + '</label><select id="rpAnStyle">' +
      ['inline', 'above'].map((v) => '<option value="' + v + '"' + (X.anStyle === v ? ' selected' : '') + '>' + esc(L('rp.an_' + v)) + '</option>').join('') + '</select>' +
      '<label class="check"><input type="checkbox" id="rpAnMissing"' + (X.anMissing ? ' checked' : '') + '> ' + esc(L('rp.anMissing')) + '</label>' +
      '<button type="button" class="btn outline" data-act="rp-an">' + esc(L('rp.anRun')) + '</button></div>' +
      (an ? '<p class="muted">' + esc(L('rp.anStats', { added: an.stats.added, lines: an.stats.lines, skipped: an.stats.skipped })) +
        (an.stats.missing ? ' ' + esc(L('rp.anNoNote', { n: an.stats.missing })) : '') + '</p><div class="code tall" data-no-i18n>' + esc(an.text) + '</div>' +
        '<div class="row-label"><button type="button" class="btn outline" data-act="rp-an-copy">' + esc(L('raw.copy')) + '</button>' +
        (path ? '<button type="button" class="btn outline" data-act="rp-an-copyfile">' + esc(L('rp.anSaveCopy')) + '</button>' +
          (X.anAsk ? '<span class="muted">' + esc(L('rp.anAsk')) + '</span><button type="button" class="btn outline" data-act="rp-an-no">' + esc(L('cancel')) +
            '</button><button type="button" class="btn primary" data-act="rp-an-yes">' + esc(L('rp.anWriteBack')) + '</button>'
            : '<button type="button" class="ghost" data-act="rp-an-ask">' + esc(L('rp.anWriteBack')) + '</button>') : '') + '</div>' : '');
    const tdBody = !path ? '<p class="muted">' + esc(L('rp.tdNeedFile')) + '</p>'
      : '<p class="muted">' + esc(L('rp.tdSub')) + '</p><div class="row-label"><button type="button" class="btn outline" data-act="rp-td">' + esc(L('rp.tdScan')) + '</button></div>' +
        (td ? (!td.ok ? '<p class="warn-text">' + esc(td.detail || L('error')) + '</p>'
          : !td.changed ? '<p class="muted">' + esc(L('rp.tdNone', { n: td.blocks_before })) + '</p>'
            : '<p class="warn-text">' + esc(L('rp.tdFound', { n: td.blocks_before, drop: td.dropped })) + '</p><div class="code tall" data-no-i18n>' + esc(td.text) + '</div>' +
              '<div class="row-label">' + (X.tdAsk ? '<span class="muted">' + esc(L('rp.tdAsk')) + '</span><button type="button" class="btn outline" data-act="rp-td-no">' + esc(L('cancel')) +
                '</button><button type="button" class="btn primary" data-act="rp-td-yes">' + esc(L('rp.tdWrite')) + '</button>'
                : '<button type="button" class="btn primary" data-act="rp-td-ask">' + esc(L('rp.tdWrite')) + '</button>') + '</div>') : '');
    return '<div class="sec-title">' + esc(L('rp.tools')) + '</div>' + fold(L('rp.anH'), anBody, !!an) + fold(L('rp.tdH'), tdBody, !!td) +
      '<div class="row-label"><button type="button" class="btn outline" data-act="rp-copy">' + esc(L('rp.copy')) + '</button><a class="btn outline" href="#/raw">' + esc(L('raw.h1')) + '</a></div>';
  }

  function render() {
    const head = A.backLink() + '<h1>' + esc(L('rp.h1')) + '</h1><p class="lede">' + esc(L('rp.sub')) + '</p>' + source();
    if (X.busy) return head + '<p class="muted">' + esc(L('loading')) + '</p>';
    if (!X.r) return head + '<div class="list"><div class="empty">' + esc(L('rp.empty')) + '</div></div>';
    if (!X.r.ok) return head + '<div class="list"><div class="empty">' + esc(X.r.detail) + '</div></div>';
    return head + report(X.r) + tools();
  }

  async function annotate(extra) {
    const b = Object.assign({ style: X.anStyle, only_missing: X.anMissing }, X.src.path ? { path: X.src.path } : { text: X.src.text }, extra || {});
    return API.post('/api/annotate', b);
  }
  const fail = (r) => { A.toast((r && r.detail) || L('error'), { err: true }); };
  async function rerun(src) { await run(src); A.render(); }

  A.view('report', {
    load, render, foot: null, cls: 'page',
    acts: {
      async 'rp-paste'() { const t = document.getElementById('rpPaste').value; if (!t.trim()) { A.toast(L('rp.pasteEmpty'), { err: true }); return; } await rerun({ text: t, name: L('rp.pasteName') }); },
      async 'rp-an'() { const r = await annotate(); if (!r || !r.ok) { fail(r); return; } X.an = r; X.anAsk = false; A.render(); },
      async 'rp-an-copy'() { try { await navigator.clipboard.writeText(X.an.text); A.toast(L('raw.copied')); } catch (e) { A.toast(L('raw.copyFail'), { err: true }); } },
      async 'rp-an-copyfile'() { const r = await annotate({ write: true }); if (!r || !r.ok) { fail(r); return; } A.toast(L('rp.anSavedCopy', { name: String(r.out_path || '').split(/[\\/]/).pop() })); },
      'rp-an-ask'() { X.anAsk = true; A.render(); },
      'rp-an-no'() { X.anAsk = false; A.render(); },
      async 'rp-an-yes'() {
        const r = await annotate({ write: true, write_back: true });
        if (!r || !r.ok) { fail(r); return; }
        await A.loadConf(); await rerun(X.src); A.toast(L('raw.saved'));
      },
      async 'rp-td'() { X.td = await API.post('/api/config/tidy', { path: X.src.path }); X.tdAsk = false; A.render(); },
      'rp-td-ask'() { X.tdAsk = true; A.render(); },
      'rp-td-no'() { X.tdAsk = false; A.render(); },
      async 'rp-td-yes'() {
        const r = await API.post('/api/config/tidy', { path: X.src.path, write: true });
        if (!r || !r.ok) { fail(r); return; }
        await A.loadConf(); await rerun(X.src); A.toast(L('raw.saved'));
      },
      async 'rp-copy'() {
        const el = document.getElementById('rpBody');
        try { await navigator.clipboard.writeText(el ? el.innerText : ''); A.toast(L('raw.copied')); } catch (e) { A.toast(L('raw.copyFail'), { err: true }); }
      }
    }
  });

  function readLocal(file) {
    const fr = new FileReader();
    fr.onload = () => rerun({ text: String(fr.result), name: file.name });
    fr.onerror = () => A.toast(L('rp.readFail'), { err: true });
    fr.readAsText(file, 'utf-8');
  }
  document.addEventListener('change', (e) => {
    if (S.view !== 'report') return;
    const id = e.target.id;
    if (id === 'rpFile' && e.target.value) rerun({ path: e.target.value });
    else if (id === 'rpLocal' && e.target.files[0]) readLocal(e.target.files[0]);
    else if (id === 'rpAnStyle') { X.anStyle = e.target.value; X.an = null; A.render(); } else if (id === 'rpAnMissing') { X.anMissing = e.target.checked; X.an = null; A.render(); }
  });
  // 整页都能拖：文件拖到哪儿都行，比一个小框好找
  document.addEventListener('dragover', (e) => { if (S.view === 'report') e.preventDefault(); });
  document.addEventListener('drop', (e) => {
    if (S.view !== 'report') return;
    e.preventDefault();
    const f = e.dataTransfer && e.dataTransfer.files[0];
    if (f) readLocal(f);
  });
})();
