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
  const X = { values: {}, chain: null, memc: null, cat: null, presets: [], combos: [], mine: null, dirs: null, name: '', ask: '' };

  const fileChain = () => (S.conf.shaders || []).slice();
  // 读取器把 vf=vapoursynth= 的脚本单独放在 conf.memc（和 shader 放在 conf.shaders 一样）
  const fileMemc = () => String(S.conf.memc || '').replace(/^"|"$/g, '');
  const chain = () => (X.chain || fileChain());
  const memc = () => (X.memc === null ? fileMemc() : X.memc);
  const base = (p) => String(p).split(/[\\/]/).pop();
  const nameOf = (p) => { const s = ((X.cat && X.cat.shaders) || []).find((x) => x.path === p); return s ? s.name : base(p); };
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
    const [cat, presets, combos, mine, dirs] = await Promise.all([
      API.catalog(S.target), API.presets(), API.get('/api/combos?target=' + encodeURIComponent(S.target)),
      API.userPresets(), API.get('/api/scandirs?target=' + encodeURIComponent(S.target))]);
    X.cat = cat && cat.ok ? cat : { shaders: [], memc: [] };
    X.presets = Array.isArray(presets) ? presets : [];
    X.combos = combos && combos.ok ? combos.combos : [];
    X.mine = mine && mine.ok ? mine.presets : [];
    X.dirs = dirs && dirs.ok ? dirs : { standard: [], extra: [] };
  }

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
    const script = (s) => card('sh-memc', s.path, s.name, s.desc || s.path, '', m === s.path);
    const pre = X.presets.map((p, i) => card('sh-preset', i, L('sh.c' + (i < 3 ? 0 : 1)) + ' · ' + L('sh.p' + (i % 3)), L('sh.pn' + i), '', false)).join('');
    const combos = X.combos.map((c, i) => card('sh-combo', i, c.name, c.note + (c.missing && c.missing.length ? ' ' + L('sh.missing', { what: c.missing.join(', ') }) : ''), '', false)).join('');
    return A.backLink() + '<h1>' + esc(L('sh.h1')) + '</h1><p class="lede">' + esc(L('sh.sub')) + '</p>' +
      '<div class="sec-title">' + esc(L('sh.chainH', { n: ch.length })) + '</div><div class="list">' +
      (ch.length ? ch.map(row).join('') : '<div class="empty">' + esc(L('sh.chainNone')) + '</div>') + '</div>' +
      (ch.length ? '<div class="row-label"><button type="button" class="ghost" data-act="sh-clear">' + esc(L('sh.clear')) + '</button></div>' : '') +
      '<div class="sec-title">' + esc(L('sh.addH')) + '</div><div class="list">' +
      (X.cat.shaders.length ? X.cat.shaders.map(add).join('') : '<div class="empty">' + esc(L('sh.noneFound')) + '</div>') + '</div>' +
      '<div class="sec-title">' + esc(L('sh.memcH')) + '</div><p class="muted">' + esc(L('sh.memcSub')) + '</p><div class="choices">' +
      card('sh-memc', '', L('sh.memcNone'), L('sh.memcNoneD'), '', !m) + X.cat.memc.map(script).join('') + '</div>' +
      '<div class="sec-title">' + esc(L('sh.presetH')) + '</div><div class="choices two">' + pre + '</div>' +
      '<div class="sec-title">' + esc(L('sh.comboH')) + '</div><div class="choices two">' + combos + '</div>';
  }

  A.view('shaders', {
    load, render, cls: 'page narrow',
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
      'sh-combo'(i) {
        const c = X.combos[+i];
        use({ params: c.params, shaders: c.shaders.length ? c.shaders : undefined, memc: c.memc || undefined }, c.name, true);
        if (c.need) setTimeout(() => A.toast(c.need, { err: true }), 900);
      }
    }
  });
})();
