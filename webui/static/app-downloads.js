/* 「下载」视图（#/downloads），取代 downloads.html。
 * ============================================================================
 * 两块：一键装 mpv-lazy（先检查、再安装、看进度），和单文件的脚本 / 字体（下载、重下、卸载）。
 * 只有点按钮才联网。会覆盖或删除文件的动作都在行内再问一次（不用 confirm()：外壳里不可靠），
 * 后端照旧先备份。没选文件夹也能打开（noTarget）：新机器正是从这里装 mpv-lazy。
 * 设计：docs/engineering/goal-first-ui.md「Full rebuild」。
 */
(function () {
  'use strict';
  const A = window.APPX;
  const { S, L, Ln } = A;
  const T = (k, v) => I18N.t(k, v);                 // 旧页的状态 / 计划行文案（不带 emoji 的那些）直接复用
  const X = { items: null, kind: '', ask: null, force: null, job: null, plan: null, planTarget: '', lazy: null, links: null, err: '' };
  const STATE = { not_installed: ['', 'dl.state.notInstalled'], installed: ['ok', 'dl.state.installed'], modified: ['warn', 'dl.state.modified'],
    missing: ['bad', 'dl.state.missing'], present_untracked: ['warn', 'dl.state.untracked'], broken: ['bad', 'dl.state.broken'] };

  async function load() {
    X.err = '';
    if (!S.target) { X.items = null; return; }
    const r = await API.get('/api/downloads?target=' + encodeURIComponent(S.target));
    if (r && r.ok) X.items = r.items || []; else { X.items = []; X.err = (r && r.detail) || L('error'); }
  }

  function size(n) {
    n = Number(n) || 0;
    return n >= 1 << 30 ? (n / (1 << 30)).toFixed(2) + ' GB' : n >= 1 << 20 ? (n / (1 << 20)).toFixed(1) + ' MB' : n >= 1 << 10 ? (n / 1024).toFixed(0) + ' KB' : n + ' B';
  }
  const bar = (pct) => '<div class="bar"><div style="width:' + (Number(pct) || 0) + '%"></div></div>';

  function lazy() {
    const p = X.plan, j = X.lazy;
    let body = '';
    if (j) {
      const res = j.result || {};
      body = j.state === 'running' ? '<p><b>' + (j.percent || 0) + '%</b> · ' + esc(j.detail || L('dl.preparing')) + '</p>' + bar(j.percent)
        : j.state === 'ok' ? '<p class="ok-text">' + esc(L('dl.done')) + '</p><p class="muted" data-no-i18n>' + esc(res.portable_config || '') + '</p>' +
          (res.portable_config ? '<div class="row-label"><button type="button" class="btn primary" data-act="dl-use" data-arg="' + esc(res.portable_config) + '">' + esc(L('dl.use')) + '</button></div>' : '')
          : '<p class="warn-text">' + esc(j.detail || L('dl.failed')) + '</p>' + (res.staged ? '<p class="muted">' + esc(L('dl.staged', { path: res.staged })) + '</p>' : '');
    } else if (p) {
      if (!p.ok) body = '<p class="warn-text">' + esc(p.detail || L('error')) + '</p>';
      else {
        const a = p.asset || {}, sp = p.space || {};
        const rows = [[T('dl.rowTag'), p.tag || T('dl.noTag')], [T('dl.rowAsset'), a.name + ' · ' + size(a.size) + (a.split ? ' ' + T('dl.splitVolumes', { n: a.volumes }) : '')],
          ['sha256', a.digest ? a.digest.slice(0, 16) + '…' : L('dl.noSha')], [T('dl.rowTarget'), p.target + (p.target_exists ? '' : ' ' + T('dl.targetWillCreate'))],
          [T('dl.rowSpace'), sp.free == null ? T('dl.spaceUnknown') : T('dl.spaceNeed', { need: size(sp.need), free: size(sp.free) })]];
        body = (p.reason ? '<p class="muted">' + esc(p.reason) + '</p>' : '') + '<div class="kv-grid">' + rows.map(([k, v]) =>
          '<div class="kv-cell"><span class="muted">' + esc(k) + '</span><span data-no-i18n>' + esc(String(v)) + '</span></div>').join('') + '</div>' +
          (p.notes || []).map((n) => '<p class="muted">' + esc(n) + '</p>').join('') +
          (p.already_installed ? '<p class="warn-text">' + esc(L('dl.already')) + '</p>' : !p.space_ok ? '<p class="warn-text">' + esc(p.space_detail || '') + '</p>'
            : '<div class="row-label"><button type="button" class="btn primary" data-act="dl-install">' + esc(L('dl.install')) + '</button></div>');
      }
    }
    return '<div class="sec-title">' + esc(L('dl.lazyH')) + '</div><p class="muted">' + esc(L('dl.lazySub')) + '</p>' +
      '<div class="row-label"><label for="dlTarget">' + esc(L('dl.into')) + '</label><input id="dlTarget" class="search" value="' + esc(X.planTarget) + '" placeholder="' +
      esc(L('dl.intoPh')) + '" spellcheck="false"><button type="button" class="btn outline" data-act="dl-plan"' + (j && j.state === 'running' ? ' disabled' : '') + '>' + esc(L('dl.check')) + '</button></div>' + body;
  }

  function row(it) {
    const [cls, key] = STATE[it.state] || ['', ''];
    const installed = it.state === 'installed' || it.state === 'modified';
    const busy = X.job && X.job.id === it.id;
    const facts = [it.dest_rel || L('dl.root'), it.author, it.license, it.installed_at ? T('dl.installedAt', { when: it.installed_at }) : '',
      it.needs ? T('dl.needs', { what: it.needs }) : '', it.archive && it.file_count ? T('dl.filesN', { n: it.file_count }) : ''].filter(Boolean).join(' · ');
    let btns;
    if (busy) btns = '<span class="muted">' + (X.job.pct || 0) + '%</span>';
    else if (X.ask && X.ask.id === it.id) {
      btns = '<span class="muted">' + esc(L(X.ask.what === 'rm' ? 'dl.askRemove' : 'dl.askReplace', { path: it.dest_rel || it.name })) + '</span>' +
        '<button type="button" class="btn outline" data-act="dl-no">' + esc(L('cancel')) + '</button><button type="button" class="btn primary" data-act="dl-yes">' +
        esc(L(X.ask.what === 'rm' ? (X.ask.force ? 'dl.removeAnyway' : 'dl.remove') : 'dl.replace')) + '</button>';
    } else {
      btns = '<button type="button" class="btn outline" data-act="dl-get" data-arg="' + esc(it.id) + '">' +
        esc(L(installed ? 'dl.again' : it.state === 'present_untracked' ? 'dl.replace' : 'dl.download')) + '</button>' +
        (installed || it.state === 'missing' ? '<button type="button" class="ghost" data-act="dl-rm" data-arg="' + esc(it.id) + '">' + esc(L('dl.remove')) + '</button>' : '') +
        (it.home ? '<a class="ghost" href="' + esc(it.home) + '" target="_blank" rel="noopener">' + esc(L('dl.home')) + '</a>' : '');
    }
    return '<div class="opt-row' + (installed ? ' on' : '') + '"><div class="txt"><b data-no-i18n>' + esc(it.name) + '</b><span class="' + (cls === 'bad' ? 'warn-text' : cls === 'warn' ? 'warn-text' : cls === 'ok' ? 'ok-text' : 'muted') + '">' +
      esc(key ? T(key) : it.state) + (it.verified ? '' : ' · ' + T('dl.unverified')) + (it.archive ? ' · ' + T('dl.archiveBadge') : '') +
      (it.files_changed ? ' · ' + T('dl.filesChangedN', { n: it.files_changed }) : '') + (it.files_missing ? ' · ' + T('dl.filesMissingN', { n: it.files_missing }) : '') + '</span>' +
      (it.note ? '<span>' + esc(it.note) + '</span>' : '') + (it.version_note ? '<span class="warn-text">' + esc(it.version_note) + '</span>' : '') +
      '<span class="muted" data-no-i18n>' + esc(facts) + '</span>' + (busy ? bar(X.job.pct) : '') + '</div><div class="dl-btns">' + btns + '</div></div>';
  }

  function files() {
    const head = '<div class="sec-title">' + esc(L('dl.filesH')) + '</div><p class="muted">' + esc(L('dl.filesSub')) + '</p>';
    if (!S.target) return head + '<div class="list"><div class="empty">' + esc(L('dl.needFolder')) + '</div></div>';
    if (X.err) return head + '<div class="list"><div class="empty">' + esc(X.err) + '</div></div>';
    const items = (X.items || []).filter((it) => !X.kind || it.kind === X.kind);
    const inst = (X.items || []).filter((it) => it.state === 'installed' || it.state === 'modified').length;
    return head + '<div class="chips">' + [['', L('all.every')], ['script', T('dl.kindScript')], ['font', T('dl.kindFont')]].map(([k, label]) =>
      '<button type="button" data-act="dl-kind" data-arg="' + k + '" aria-pressed="' + (X.kind === k) + '">' + esc(label) + '</button>').join('') +
      '<span class="muted">' + esc(T('dl.statCounts', { total: (X.items || []).length, installed: inst })) + '</span></div>' +
      '<div class="list">' + (items.map(row).join('') || '<div class="empty">' + esc(T('dl.emptyKind')) + '</div>') + '</div>' +
      '<div class="row-label"><button type="button" class="btn outline" data-act="dl-links">' + esc(L('dl.links')) + '</button></div>' +
      (X.links ? (X.links === 'busy' ? '<p class="muted">' + esc(L('dl.linksBusy')) + '</p>' : links(X.links)) : '');
  }

  function links(r) {
    const rows = r.results || [], bad = rows.filter((x) => !x.ok);
    return '<p class="' + (bad.length ? 'warn-text' : 'muted') + '">' + esc(L(bad.length ? 'dl.linksBad' : 'dl.linksOk', { total: rows.length, bad: bad.length })) + '</p>' +
      (bad.length ? '<div class="code" data-no-i18n>' + esc(bad.map((x) => x.id + '  ' + x.detail + '\n  ' + x.url).join('\n\n')) + '</div>' : '');
  }

  function render() {
    return A.backLink() + '<h1>' + esc(L('dl.h1')) + '</h1><p class="lede">' + esc(L('dl.sub')) + '</p>' + lazy() + files() +
      '<details class="fold"><summary>' + esc(L('dl.faqH')) + '</summary><ul class="plain">' +
      ['dl.faq1', 'dl.faq2', 'dl.faq3'].map((k) => '<li>' + esc(L(k)) + '</li>').join('') + '</ul></details>';
  }

  /** 进度轮询：下载是长任务，不卡界面；瞬时抖动有限重试，失败一定回调 onEnd（issue #62）。 */
  function poll(jid, onTick, onEnd, ms) {
    let fails = 0;
    const tick = async () => {
      try {
        const r = await API.get('/api/download/job?id=' + encodeURIComponent(jid));
        if (!r || !r.ok) { onEnd({ state: 'error', detail: (r && r.detail) || L('dl.failed') }); return; }
        fails = 0;
        if (r.job.state === 'running') { onTick(r.job); setTimeout(tick, ms); } else onEnd(r.job);
      } catch (e) {
        fails++;
        if (fails >= 3) {
          const msg = (e && e.message) || L('dl.failed');
          onEnd({ state: 'error', detail: T('api.connLost') + msg });
        } else setTimeout(tick, ms);
      }
    };
    setTimeout(tick, ms);
  }
  const redraw = () => { if (S.view === 'downloads') A.render(); };

  async function get(id, overwrite) {
    const it = X.items.find((x) => x.id === id);
    const r = await API.post('/api/download/start', { target: S.target, id, overwrite: !!overwrite });
    if (!r || !r.ok) { A.toast((r && r.detail) || L('error'), { err: true }); return; }
    X.job = { id, pct: 0 }; redraw();
    poll(r.job, (j) => { X.job.pct = j.percent || 0; redraw(); }, async (j) => {
      X.job = null;
      // 成功用本地文案（后端 detail 是中文长句）；失败才把后端原因给出来
      if (j.state === 'ok') A.toast(L('dl.got', { name: (it && it.name) || id })); else A.toast(j.detail || L('error'), { err: true });
      await load(); redraw();
    }, 700);
  }

  A.view('downloads', {
    load, render, foot: null, cls: 'page', noTarget: true,
    acts: {
      'dl-kind'(k) { X.kind = k; A.render(); },
      'dl-get'(id) {
        const it = X.items.find((x) => x.id === id);
        if (it && it.state !== 'not_installed' && it.state !== 'missing') { X.ask = { id, what: 'get' }; A.render(); return; }
        get(id, false);
      },
      'dl-rm'(id) { X.ask = { id, what: 'rm' }; A.render(); },
      'dl-no'() { X.ask = null; A.render(); },
      async 'dl-yes'() {
        const ask = X.ask; X.ask = null;
        if (ask.what === 'get') { get(ask.id, true); return; }
        const r = await API.post('/api/download/remove', { target: S.target, id: ask.id, force: !!ask.force });
        if (r && !r.ok && r.modified && !ask.force) { X.ask = { id: ask.id, what: 'rm', force: true }; A.toast(r.detail || L('error'), { err: true }); A.render(); return; }
        if (r && r.ok) A.toast(L('dl.removed', { name: ((X.items.find((x) => x.id === ask.id) || {}).name) || ask.id })); else A.toast((r && r.detail) || L('error'), { err: true });
        await load(); A.render();
      },
      async 'dl-plan'() {
        X.planTarget = (document.getElementById('dlTarget').value || '').trim();
        X.lazy = null; X.plan = { ok: true, reason: L('dl.planBusy') }; A.render();
        X.plan = await API.installPlan(X.planTarget, '') || { ok: false };
        if (X.plan.ok && !X.planTarget) X.planTarget = X.plan.target || '';
        redraw();
      },
      async 'dl-install'() {
        const r = await API.installStart({ target: X.planTarget });
        if (!r || !r.ok) { A.toast((r && r.detail) || L('error'), { err: true }); return; }
        X.lazy = { state: 'running', percent: 0 }; A.render();
        poll(r.job, (j) => { X.lazy = j; redraw(); }, (j) => { X.lazy = j; redraw(); }, 800);
      },
      async 'dl-use'(path) { await A.setTarget(path); location.hash = '#/home'; },
      async 'dl-links'() { X.links = 'busy'; A.render(); X.links = await API.post('/api/download/check', {}); redraw(); }
    }
  });
})();
