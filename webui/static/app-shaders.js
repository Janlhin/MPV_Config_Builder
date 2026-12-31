/* 「Shader 与预设」视图（#/shaders），取代 advanced.html。
 * ============================================================================
 * 改动不自己写盘：shader 链写成 glsl-shaders、补帧 / 超分脚本写成 vf=vapoursynth，
 * 全部挂到 APPX.pending，和目标页走同一条保存 / 撤销。设计：
 * docs/engineering/goal-first-ui.md「Full rebuild」。
 */
(function () {
  'use strict';
  const A = window.APPX;
  const { S, L } = A;

  // chain / memc 为 null = 没动过（沿用文件里的）；values 是预设带来的其余键
  const X = { values: {}, chain: null, memc: null, cat: null, presets: [], combos: [], mine: null, dirs: null, other: [], name: '', ask: '',
    vpy: [], fuse: { sel: [], name: '', text: '', warn: [], path: '' } };

  const fileChain = () => (S.conf.shaders || []).slice();
  // 读取器把 vf=vapoursynth= 的脚本单独放在 conf.memc（和 shader 放在 conf.shaders 一样）
  const fileMemc = () => String(S.conf.memc || '').replace(/^"|"$/g, '');
  const chain = () => (X.chain || fileChain());
  const memc = () => (X.memc === null ? fileMemc() : X.memc);
  const base = (p) => String(p).split(/[\\/]/).pop();
  const nameOf = (p) => { const s = ((X.cat && X.cat.shaders) || []).find((x) => x.path === p); return s ? s.name : base(p); };
  // vs 目录里的绝对路径 → mpv 的 ~~/vs/ 写法（和选项库、合成脚本一致）
  const toMpv = (p) => String(p).replace(/^.*[\\/]vs[\\/]/i, '~~/vs/');
  const same = (a, b) => a.join(';').toLowerCase() === b.join(';').toLowerCase();

  A.pending(() => {
    const values = Object.assign({}, X.values), disable = [];
    let count = Object.keys(values).length;
    if (X.chain && !same(X.chain, fileChain())) {
      count++;
      if (X.chain.length) values['glsl-shaders'] = '"' + X.chain.join(';') + '"'; else disable.push('glsl-shaders');
    }
    if (X.memc !== null && X.memc !== fileMemc()) {
      count++;
      if (X.memc) values.vf = 'vapoursynth="' + X.memc + '"'; else disable.push('vf');
    }
    return { values, disable, count };
  }, () => { X.values = {}; X.chain = null; X.memc = null; });

  async function load() {
    const [cat, presets, combos, mine, dirs, scan, vpy] = await Promise.all([
      API.catalog(S.target), API.presets(), API.get('/api/combos?target=' + encodeURIComponent(S.target)),
      API.userPresets(), API.get('/api/scandirs?target=' + encodeURIComponent(S.target)), API.scan(S.target),
      API.get('/api/vpy/list?target=' + encodeURIComponent(S.target))]);
    X.cat = cat && cat.ok ? cat : { shaders: [], memc: [] };
    X.presets = Array.isArray(presets) ? presets : [];
    X.combos = combos && combos.ok ? combos.combos : [];
    X.mine = mine && mine.ok ? mine.presets : [];
    X.dirs = dirs && dirs.ok ? dirs : { standard: [], extra: [] };
    X.vpy = vpy && vpy.ok ? vpy.scripts || [] : [];
    // 选项库没收录、但扫描目录里确实有的 .glsl（含手动添加的目录）：按文件名列出
    const known = new Set(X.cat.shaders.map((s) => s.path.toLowerCase()));
    X.other = ((scan && scan.ok && scan.shaders) || []).map((f) => (/^[a-z]:|^[\\/]/i.test(f) ? f : '~~/' + f))
      .filter((p) => !known.has(p.toLowerCase())).map((p) => ({ name: base(p), path: p }));
  }

  async function pickFolder() {                // 同开始页的「浏览…」：后端线程开对话框，有上限轮询
    let r;
    try {
      r = await API.pickDir({ start: true, initial: S.target });
      for (let i = 0; r && r.ok && !r.done && i < 120; i++) {
        await new Promise((res) => setTimeout(res, 300));
        r = await API.pickDir();
      }
      if (r && r.ok && !r.done) { A.toast(L('start.bad'), { err: true }); return ''; }
      if (!r || !r.ok) { A.toast((r && r.detail) || L('error'), { err: true }); return ''; }
      return r.path || '';
    } catch (e) {
      A.toast((e && e.message) || L('error'), { err: true });
      return '';
    }
  }

  function download(name, text) {             // 走浏览器下载，不往任意路径写盘（同旧版）
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
    a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  }

  const current = () => ({ values: X.values, shaders: chain(), memc: memc(), disable: [] });

  /** 一组设置（预设 / 组合 / 我的预设）放进待保存。keepValues：内置预设是叠加，我的预设是整套替换。 */
  function use(st, label, keepValues) {
    const v = Object.assign({}, st.values || st.params || {});
    const sh = v['glsl-shaders'];
    delete v['glsl-shaders'];
    X.values = Object.assign(keepValues ? X.values : {}, v);
    const paths = st.shaders || st.shader_paths || (sh ? A.unq(sh).split(/[;,]/).filter(Boolean) : null);
    if (paths) X.chain = paths.slice();
    if (st.memc !== undefined) X.memc = st.memc || '';
    A.render();
    A.toast(L('sh.applied', { label }));
  }

  const card = (act, arg, title, desc, side, on) => '<button type="button" class="choice" data-act="' + act + '" data-arg="' + esc(arg) + '"' +
    (on ? ' aria-pressed="true"' : '') + '><span class="txt"><b>' + esc(title) + '</b><span>' + esc(desc) + '</span></span>' +
    (side ? '<span class="cost">' + esc(side) + '</span>' : '') + '</button>';

  function render() {
    if (!X.cat) return A.backLink() + '<p class="lede">' + esc(L('loading')) + '</p>';
    const ch = chain(), m = memc();
    const row = (p, i) => '<div class="sh-row"><span class="n">' + (i + 1) + '</span><span class="txt"><b>' + esc(nameOf(p)) + '</b><code data-no-i18n>' +
      esc(p) + '</code></span>' +
      '<button type="button" class="ghost icon" data-act="sh-up" data-arg="' + i + '"' + (i ? '' : ' disabled') + ' aria-label="' + esc(L('sh.up')) + '">↑</button>' +
      '<button type="button" class="ghost icon" data-act="sh-down" data-arg="' + i + '"' + (i < ch.length - 1 ? '' : ' disabled') + ' aria-label="' + esc(L('sh.down')) + '">↓</button>' +
      '<button type="button" class="ghost icon" data-act="sh-del" data-arg="' + i + '" aria-label="' + esc(L('sh.remove')) + '">✕</button></div>';
    const add = (s) => '<div class="sh-row"><span class="txt"><b>' + esc(s.name) + '</b><span>' + esc(s.desc || '') + '</span></span>' +
      '<span class="cost">' + esc(L('sh.load', { n: s.load })) + '</span><button type="button" class="btn" data-act="sh-add" data-arg="' + esc(s.path) + '"' +
      (ch.indexOf(s.path) >= 0 ? ' disabled>' + esc(L('sh.inChain')) : '>' + esc(L('sh.add'))) + '</button></div>';
    const script = (s) => card('sh-memc', s.path, s.name, s.desc || s.path, '', m.toLowerCase() === s.path.toLowerCase());
    // 选项库收录的脚本 + vs 目录里其余的 .vpy（含刚合成的）+ 文件里正挂着但两边都没有的那条
    const known = new Set(X.cat.memc.map((s) => s.path.toLowerCase()));
    const scripts = X.cat.memc.concat(X.vpy.map((s) => ({ name: s.name, desc: s.role_label, path: toMpv(s.path) }))
      .filter((s) => !known.has(s.path.toLowerCase()) && known.add(s.path.toLowerCase())));
    if (m && !known.has(m.toLowerCase())) scripts.push({ name: base(m), desc: m, path: m });
    const pre = X.presets.map((p, i) => card('sh-preset', i, L('sh.c' + (i < 3 ? 0 : 1)) + ' · ' + L('sh.p' + (i % 3)), L('sh.pn' + i), '', false)).join('');
    const combos = X.combos.map((c, i) => card('sh-combo', i, c.name, c.note + (c.missing && c.missing.length ? ' ' + L('sh.missing', { what: c.missing.join(', ') }) : ''), '', false)).join('');
    return A.backLink() + '<h1>' + esc(L('sh.h1')) + '</h1><p class="lede">' + esc(L('sh.sub')) + '</p>' +
      '<div class="sec-title">' + esc(L('sh.chainH', { n: ch.length })) + '</div><div class="list">' +
      (ch.length ? ch.map(row).join('') : '<div class="empty">' + esc(L('sh.chainNone')) + '</div>') + '</div>' +
      (ch.length ? '<div class="row-label"><button type="button" class="ghost" data-act="sh-clear">' + esc(L('sh.clear')) + '</button></div>' : '') +
      '<div class="sec-title">' + esc(L('sh.addH')) + '</div><div class="list">' +
      (X.cat.shaders.length ? X.cat.shaders.map(add).join('') : '<div class="empty">' + esc(L('sh.noneFound')) + '</div>') + '</div>' +
      (X.other.length ? '<div class="sec-title">' + esc(L('sh.otherH')) + '</div><div class="list">' +
        X.other.map((s) => add(Object.assign({ desc: s.path, load: '?' }, s))).join('') + '</div>' : '') +
      '<div class="sec-title">' + esc(L('sh.memcH')) + '</div><p class="muted">' + esc(L('sh.memcSub')) + '</p><div class="choices">' +
      card('sh-memc', '', L('sh.memcNone'), L('sh.memcNoneD'), '', !m) + scripts.map(script).join('') + '</div>' + fuse() +
      '<div class="sec-title">' + esc(L('sh.presetH')) + '</div><div class="choices two">' + pre + '</div>' +
      '<div class="sec-title">' + esc(L('sh.comboH')) + '</div><div class="choices two">' + combos + '</div>' + mine() + dirs();
  }

  /** 把几个 vpy 脚本合成一个（去交错 + 降噪 + 补帧…），后端按角色排好顺序并校验。 */
  function fuse() {
    const list = X.vpy, F = X.fuse;
    if (list.filter((s) => s.fusable).length < 2) return '';
    const row = (s) => '<label class="sh-row' + (s.fusable ? '' : ' off') + '"><input type="checkbox" data-fuse="' + esc(s.path) + '"' +
      (F.sel.indexOf(s.path) >= 0 ? ' checked' : '') + (s.fusable ? '' : ' disabled') + '><span class="txt"><b data-no-i18n>' + esc(s.name) + '</b><span>' +
      esc(s.fusable ? s.role_label : (s.reason || s.role_label)) + '</span></span></label>';
    return '<details class="fold"' + (F.sel.length || F.text ? ' open' : '') + '><summary>' + esc(L('sh.fuseH')) + '</summary><p class="muted">' +
      esc(L('sh.fuseSub')) + '</p><div class="list">' + list.map(row).join('') + '</div>' +
      '<div class="row-label"><label class="sr" for="fuseName">' + esc(L('sh.fuseName')) + '</label><input id="fuseName" class="search" value="' + esc(F.name) +
      '" placeholder="' + esc(L('sh.fuseName')) + '" autocomplete="off"><button type="button" class="btn" data-act="fuse-go"' + (F.sel.length > 1 ? '' : ' disabled') + '>' +
      esc(L('sh.fuseGo')) + '</button></div>' +
      (F.warn.length ? '<p class="muted">' + F.warn.map(esc).join('<br>') + '</p>' : '') +
      (F.text ? '<div class="code" data-no-i18n>' + esc(F.text) + '</div>' +
        (F.path ? '<div class="row-label"><span class="muted" data-no-i18n>' + esc(F.path) + '</span><span class="grow"></span><button type="button" class="btn primary" data-act="fuse-use">' +
          esc(L('sh.fuseUse')) + '</button></div>' : '') : '') + '</details>';
  }

  function mine() {
    const dup = X.mine.find((p) => p.name === X.name.trim());
    const row = (p) => '<div class="sh-row"><span class="txt"><b>' + esc(p.name) + '</b><span>' + esc(L('sh.mineItems', { n: Object.keys((p.state || {}).values || {}).length + ((p.state || {}).shaders || []).length + ((p.state || {}).memc ? 1 : 0) })) + '</span></span>' +
      (X.ask === p.id
        ? '<span class="muted">' + esc(L('sh.mineDelQ')) + '</span><button type="button" class="btn primary" data-act="mine-del-do" data-arg="' + esc(p.id) + '">' +
          esc(L('sh.mineDel')) + '</button><button type="button" class="ghost" data-act="mine-del-no">' + esc(L('cancel')) + '</button>'
        : '<button type="button" class="btn" data-act="mine-use" data-arg="' + esc(p.id) + '">' + esc(L('sh.mineUse')) + '</button>' +
          '<button type="button" class="ghost" data-act="mine-export" data-arg="' + esc(p.id) + '">' + esc(L('sh.mineExport')) + '</button>' +
          '<button type="button" class="ghost" data-act="mine-del" data-arg="' + esc(p.id) + '">' + esc(L('sh.mineDel')) + '</button>') + '</div>';
    return '<div class="sec-title">' + esc(L('sh.mineH')) + '</div><p class="muted">' + esc(L('sh.mineSub')) + '</p><div class="list">' +
      (X.mine.length ? X.mine.map(row).join('') : '<div class="empty">' + esc(L('sh.mineNone')) + '</div>') + '</div>' +
      '<div class="row-label"><label class="sr" for="mineName">' + esc(L('sh.mineName')) + '</label><input id="mineName" class="search" value="' +
      esc(X.name) + '" placeholder="' + esc(L('sh.mineName')) + '" autocomplete="off">' +
      '<button type="button" class="btn" data-act="mine-save"' + (X.name.trim() ? '' : ' disabled') + '>' +
      esc(dup ? L('sh.mineReplace') : L('sh.mineSave')) + '</button>' +
      '<button type="button" class="ghost" data-act="mine-import">' + esc(L('sh.mineImport')) + '</button>' +
      '<input type="file" id="mineFile" accept=".json,application/json" hidden></div>';
  }

  function dirs() {
    const d = X.dirs;
    const row = (p, extra) => '<div class="sh-row"><span class="txt"><code data-no-i18n>' + esc(p) + '</code><span>' +
      esc(L(extra ? 'sh.dirExtra' : 'sh.dirStd')) + '</span></span>' +
      (extra ? '<button type="button" class="ghost" data-act="dir-del" data-arg="' + esc(p) + '">' + esc(L('sh.remove')) + '</button>' : '') + '</div>';
    return '<div class="sec-title">' + esc(L('sh.dirsH')) + '</div><div class="list">' +
      d.standard.map((p) => row(p, false)).concat(d.extra.map((p) => row(p, true))).join('') + '</div>' +
      '<div class="row-label"><button type="button" class="btn" data-act="dir-add">' + esc(L('sh.dirAdd')) + '</button></div>';
  }

  A.view('shaders', {
    load, render, cls: 'page narrow',
    input(e) {
      if (e.target.id === 'fuseName') { X.fuse.name = e.target.value; return true; }
      if (e.target.id !== 'mineName') return false;
      X.name = e.target.value;
      const b = document.querySelector('[data-act="mine-save"]');
      if (b) { b.disabled = !X.name.trim(); b.textContent = L(X.mine.some((p) => p.name === X.name.trim()) ? 'sh.mineReplace' : 'sh.mineSave'); }
      return true;
    },
    // 三层叠加的方块：shader 是一层层叠上去的处理
    tool: { label: 'sh.tile', icon: '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/><path d="M3 17.5l9 5 9-5" opacity=".55"/>' },
    acts: {
      'sh-up'(i) { const c = chain().slice(); i = +i; [c[i - 1], c[i]] = [c[i], c[i - 1]]; X.chain = c; A.render(); },
      'sh-down'(i) { const c = chain().slice(); i = +i; [c[i + 1], c[i]] = [c[i], c[i + 1]]; X.chain = c; A.render(); },
      'sh-del'(i) { const c = chain().slice(); c.splice(+i, 1); X.chain = c; A.render(); },
      'sh-add'(p) { X.chain = chain().concat([p]); A.render(); },
      'sh-clear'() { X.chain = []; A.render(); },
      'sh-memc'(p) { X.memc = p || ''; A.render(); },
      async 'sh-preset'(i) {
        const p = X.presets[+i];
        const r = await API.basicPreview({ target: S.target, content: p.content, prefer: p.prefer, write_mode: 'merge' });
        if (!r || !r.ok) { A.toast((r && r.detail) || L('error'), { err: true }); return; }
        use({ params: r.params, shader_paths: r.shader_paths || [] }, L('sh.c' + (+i < 3 ? 0 : 1)) + ' · ' + L('sh.p' + (+i % 3)), true);
      },
      async 'mine-save'() {
        const name = X.name.trim(), st = current();
        if (!Object.keys(st.values).length && !st.shaders.length && !st.memc) { A.toast(L('sh.mineEmpty'), { err: true }); return; }
        const r = await API.userPresetSave({ name, state: st, overwrite: X.mine.some((p) => p.name === name) });
        if (!r || !r.ok) { A.toast((r && r.detail) || L('error'), { err: true }); return; }
        X.name = ''; await load(); A.render(); A.toast(L('sh.mineSaved', { name }));
      },
      'mine-use'(id) { const p = X.mine.find((x) => x.id === id); if (p) use(p.state || {}, p.name, false); },
      async 'mine-export'(id) {
        const r = await API.userPresetExport({ id });
        if (!r || !r.ok) { A.toast((r && r.detail) || L('error'), { err: true }); return; }
        download(r.filename, r.text); A.toast(L('sh.mineExported', { name: r.filename }));
      },
      'mine-del'(id) { X.ask = id; A.render(); },
      'mine-del-no'() { X.ask = ''; A.render(); },
      async 'mine-del-do'(id) {
        const r = await API.userPresetDelete({ id });
        X.ask = '';
        if (!r || !r.ok) { A.toast((r && r.detail) || L('error'), { err: true }); return; }
        await load(); A.render();
      },
      async 'fuse-go'() {
        const F = X.fuse;
        const r = await API.post('/api/vpy/fuse', { target: S.target, scripts: F.sel, name: F.name.trim(), write: true, overwrite: false });
        F.warn = (r && r.warnings) || [];
        if (!r || !r.ok) { A.render(); A.toast((r && r.detail) || L('error'), { err: true }); return; }
        F.text = r.text || ''; F.path = r.path || '';
        const v = await API.get('/api/vpy/list?target=' + encodeURIComponent(S.target));
        if (v && v.ok) X.vpy = v.scripts || [];
        A.render(); A.toast(L('sh.fuseDone', { name: base(F.path || r.filename || '') }));
      },
      'fuse-use'() { X.memc = toMpv(X.fuse.path); A.render(); },
      'mine-import'() { document.getElementById('mineFile').click(); },
      async 'dir-add'() {
        const p = await pickFolder();
        if (!p) return;
        const r = await API.post('/api/scandirs/add', { dir: p });
        if (!r || !r.ok) { A.toast((r && r.detail) || L('error'), { err: true }); return; }
        await load(); A.render();
      },
      async 'dir-del'(p) { await API.post('/api/scandirs/remove', { dir: p }); await load(); A.render(); },
      'sh-combo'(i) {
        const c = X.combos[+i];
        use({ params: c.params, shaders: c.shaders.length ? c.shaders : undefined, memc: c.memc || undefined }, c.name, true);
        if (c.need) setTimeout(() => A.toast(c.need, { err: true }), 900);
      }
    }
  });

  // 导入：文件内容交给后端校验（规则只在 core/presetfile.py 一份），通过后放进待保存
  document.addEventListener('change', async (e) => {
    const fp = e.target.dataset && e.target.dataset.fuse;
    if (fp) {
      const F = X.fuse;
      F.sel = e.target.checked ? F.sel.concat([fp]) : F.sel.filter((x) => x !== fp);
      const b = document.querySelector('[data-act="fuse-go"]');
      if (b) b.disabled = F.sel.length < 2;
      return;
    }
    if (e.target.id !== 'mineFile') return;
    const f = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!f) return;
    const r = await API.userPresetLoad({ text: await f.text() });
    if (!r || !r.ok) { A.toast((r && r.detail) || L('error'), { err: true }); return; }
    use(r.preset.state || {}, r.preset.name || f.name.replace(/\.json$/i, ''), false);
  });
})();
