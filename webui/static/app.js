"use strict";
/* 目标优先界面（app.html）。
 * ============================================================================
 * 用户先说「想改善什么」，这里再换算成要写的键。写盘一律走后端已有的路径：
 *   /api/config/apply（merge：只改动到的行、先备份、按原编码写回）
 *   /api/restore（撤销 = 用刚才那份备份覆盖回去）
 * 所以本文件只管「怎么问、怎么显示」，不碰写文件的规矩。设计说明：
 * docs/engineering/goal-first-ui.md
 *
 * 路由用 location.hash（#/home、#/goal/sharp、#/all、#/check、#/keys、#/backups、#/start），
 * 浏览器后退键可用；一个页面、不整页刷新 —— 切屏不再重新载入全部脚本与数据。
 * 文案一律 L('键') → I18N.t('app.键')，两种语言都在 i18n.js。
 */
(function () {
    'use strict';
    const L = (k, v) => (window.I18N ? I18N.t(('app.' + k), v) : k);
    // 英文要分单复数：n 为 1 时取「键1」，中文两条写成一样
    const Ln = (k, n) => L(n === 1 ? k + '1' : k, { n: n });
    const $ = (id) => document.getElementById(id);
    // 选项库的分组名是中文原名（后端数据），英文在 i18n.js 的 app.grp.*；没收录就原样显示
    const grp = (g) => { const s = L('grp.' + g); return s === 'app.grp.' + g ? g : s; };
    const ICON = {
        sharp: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
        smooth: '<path d="M3 12h4M3 7h8M3 17h8"/><path d="M14 6l6 6-6 6"/>',
        subs: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 15h4M13 15h4M7 11h10"/>',
        power: '<rect x="2" y="7" width="18" height="10" rx="2"/><path d="M22 11v2M6 10v4M10 10v4"/>',
        check: '<path d="M9 12l2 2 4-4"/><path d="M12 3l8 4v5c0 5-3.5 8-8 9-4.5-1-8-4-8-9V7z"/>',
        keys: '<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
        all: '<path d="M4 7h16M4 12h16M4 17h10"/>',
        backups: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
        back: '<path d="M15 6l-6 6 6 6"/>',
        ok: '<path d="M5 12l5 5 9-10"/>'
    };
    const svg = (name, size, extra) => '<svg width="' + (size || 26) + '" height="' + (size || 26) +
        '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="' + (extra || 1.8) +
        '" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + ICON[name] + '</svg>';
    // 效果示意图（不是用户的视频）：卡片小图 260×128、目标页大图 500×440，左「之前」右「之后」。
    // 颜色只用 app.css 里的 .s-* / .f-* 类，跟着深浅主题走。
    const ART = {
        sharp: ['<path class="s-dim" stroke-width="5" d="M30 98V86h12V74h12V62h12V50h12V38h12V26h12"/><path class="s-acc" stroke-width="2" d="M130 18v92"/>' +
                '<path class="s-lit" stroke-width="5" stroke-linecap="round" d="M160 98l72-72"/>',
            '<path class="s-dim" stroke-width="10" d="M40 360v-24h24v-24h24v-24h24v-24h24v-24h24v-24h24v-24h24v-24h24"/>' +
                '<path class="s-lit" stroke-width="10" stroke-linecap="round" d="M276 360l184-192"/>'],
        smooth: ['<circle class="f-lit" cx="70" cy="64" r="16" opacity=".2"/><circle class="f-lit" cx="108" cy="64" r="16" opacity=".35"/>' +
                '<circle class="f-lit" cx="146" cy="64" r="16" opacity=".6"/><circle class="f-lit" cx="184" cy="64" r="16"/>',
            '<circle class="f-dim" cx="60" cy="220" r="18"/><circle class="f-dim" cx="140" cy="220" r="18"/><circle class="f-dim" cx="220" cy="220" r="18"/>' +
                [.12, .2, .3, .42, .56, .75, 1].map((o, i) => '<circle class="f-lit" cx="' + (280 + i * 30) + '" cy="220" r="18" opacity="' + o + '"/>').join('')],
        subs: ['<rect class="f-pane" x="40" y="20" width="180" height="46" rx="6"/><rect class="f-lit" x="56" y="78" width="148" height="12" rx="6"/>' +
                '<rect class="f-lit" x="80" y="98" width="100" height="12" rx="6"/>',
            '<rect class="s-dim" stroke-width="3" x="30" y="90" width="200" height="270" rx="10"/><rect class="s-dim" stroke-width="3" x="270" y="90" width="200" height="270" rx="10"/>' +
                '<rect class="f-dim" x="80" y="300" width="100" height="8" rx="4"/><rect class="f-dim" x="95" y="316" width="70" height="8" rx="4"/>' +
                '<rect class="f-lit" x="290" y="282" width="160" height="20" rx="10"/><rect class="f-lit" x="315" y="312" width="110" height="20" rx="10"/>'],
        power: ['<rect class="s-lit" stroke-width="4" x="76" y="40" width="100" height="48" rx="8"/><rect class="f-lit" x="180" y="56" width="8" height="16" rx="2"/>' +
                '<rect class="f-acc" x="86" y="50" width="34" height="28" rx="3"/>',
            '<rect class="s-dim" stroke-width="6" x="40" y="180" width="160" height="80" rx="12"/><rect class="f-dim" x="204" y="206" width="10" height="28" rx="3"/>' +
                '<rect class="f-dim" x="54" y="194" width="40" height="52" rx="4"/>' +
                '<rect class="s-lit" stroke-width="6" x="280" y="180" width="160" height="80" rx="12"/><rect class="f-lit" x="444" y="206" width="10" height="28" rx="3"/>' +
                '<rect class="f-acc" x="294" y="194" width="118" height="52" rx="4"/>']
    };
    const art = (id, big) => !ART[id] ? '' : '<svg viewBox="0 0 ' + (big ? '500 440' : '260 128') + '" fill="none" aria-hidden="true">' +
        ART[id][big ? 1 : 0] + (big ? '<path class="s-acc" stroke-width="3" d="M250 40v360"/>' : '') + '</svg>';
    /* ------------------------------------------------------------- 状态 */
    const S = {
        view: 'home', arg: '',
        target: '', status: null,
        conf: { values: {}, raw: '' }, // 当前 mpv.conf（读出来的）
        goals: [], fixes: {}, content: 'anime',
        sel: {}, // 目标 id → 选项 id
        custom: {}, // 「全部设置」里改的键
        fixed: {}, // 体检里点了「修复」的规则 id
        lastBackup: null,
        all: { q: '', group: '', items: [], groups: [], total: 0, timer: null, loadSeq: 0,
            tags: null, tag: '', every: null, newKey: '', newVal: '' }, // tags：我的分组（键 → 分组 id）
        check: null,
        keys: null, keyEdits: {}, capture: null, clash: null,
        backups: null, openBk: null, confirmBk: null, bkText: {},
        candidates: [], pick: '', picking: false
    };
    // 扩展视图（app-*.js）的登记处：路由、待保存改动、保存后清理。设计见 goal-first-ui.md「Full rebuild」
    const EXT = { views: {}, pend: [], saved: [], inputs: [] };
    // 有 tool 的扩展视图出现在主页工具行和双栏侧栏里
    const extTools = () => Object.keys(EXT.views).filter((n) => EXT.views[n].tool).map((n) => Object.assign({ name: n }, EXT.views[n].tool));
    // localStorage 可能被旧版本 / 浏览器同步写成 "null"、"123"、数组等合法 JSON 非对象，
    // 不校验的话 boot() 读 .target 直接 TypeError 白屏（issue #62）。
    const store = {
        get() {
            try {
                const v = JSON.parse(localStorage.getItem('mpvcb') || '{}');
                return (v && typeof v === 'object' && !Array.isArray(v)) ? v : {};
            }
            catch (e) {
                return {};
            }
        },
        set(patch) {
            try {
                localStorage.setItem('mpvcb', JSON.stringify(Object.assign({}, store.get(), patch)));
            }
            catch (e) { /* 隐私模式 */ }
        }
    };
    // 双栏布局（进阶，可选）：同一份数据、同一条写盘路径，只换排布
    const panes = () => store.get().layout === 'panes';
    const sep = (p) => (p.indexOf('\\') >= 0 ? '\\' : '/');
    const confPath = () => S.target.replace(/[\\/]+$/, '') + sep(S.target) + 'mpv.conf';
    const unq = (v) => String(v == null ? '' : v).trim().replace(/^"(.*)"$/, '$1');
    /* ------------------------------------------------------------- 待保存的改动 */
    function pending() {
        const values = {}, disable = new Set();
        let count = 0;
        S.goals.forEach((g) => {
            const o = g.options.find((x) => x.id === S.sel[g.id]);
            if (!o || o.id === 'leave' || !o.available)
                return;
            count++;
            Object.assign(values, o.values);
            o.disable.forEach((k) => disable.add(k));
        });
        Object.keys(S.fixed).forEach((id) => {
            const f = S.fixes[id];
            if (!f)
                return;
            count++;
            Object.assign(values, f.values);
            f.disable.forEach((k) => disable.add(k));
        });
        Object.keys(S.custom).forEach((k) => { count++; values[k] = S.custom[k]; });
        EXT.pend.forEach((fn) => {
            const x = fn();
            if (!x || !x.count)
                return;
            count += x.count;
            Object.assign(values, x.values || {});
            (x.disable || []).forEach((k) => disable.add(k));
        });
        Object.keys(values).forEach((k) => disable.delete(k));
        return { values, disable: Array.from(disable), count };
    }
    function payload(p) {
        return { target: S.target, write_mode: 'merge', source: confPath(),
            state: { values: p.values, disable: p.disable } };
    }
    /** 选项的每个键是否都已是这个值，且它要注释掉的键在文件里确实不在。
     *  glsl-shaders 由 loader 单独放在 conf.shaders 里，vf=vapoursynth= 的脚本放在 conf.memc。 */
    function matches(o) {
        const keys = Object.keys(o.values);
        if (!keys.length)
            return false;
        // 「轻度」会注释掉 glsl-shaders：文件里还挂着 shader 时它就不算「正在使用」
        const gone = (o.disable || []).every((k) => (k === 'glsl-shaders' ? !(S.conf.shaders || []).length
            : k === 'vf' ? !S.conf.memc && !unq(S.conf.values.vf) : !unq(S.conf.values[k])));
        return gone && keys.every((k) => {
            if (k === 'glsl-shaders') {
                const want = unq(o.values[k]).split(/[;,]/).filter(Boolean).join(';').toLowerCase();
                return want === (S.conf.shaders || []).join(';').toLowerCase();
            }
            if (k === 'vf' && S.conf.memc) {
                const m = /vapoursynth="?([^"]+)"?/.exec(unq(o.values.vf));
                return !!m && m[1].toLowerCase() === unq(S.conf.memc).toLowerCase();
            }
            return unq(S.conf.values[k]) === unq(o.values[k]);
        });
    }
    /** 当前在用的选项：全部键都对上的里面取键最多的那个（「轻度」是「均衡」的子集）。 */
    function inUseId(g) {
        let best = null;
        g.options.forEach((o) => {
            if (matches(o) && (!best || Object.keys(o.values).length > Object.keys(best.values).length))
                best = o;
        });
        return best ? best.id : '';
    }
    /* ------------------------------------------------------------- 数据载入 */
    async function loadConf() {
        if (!S.target)
            return;
        const r = await API.configLoad(confPath());
        S.conf = r && r.ok ? r : { values: {}, raw: '' };
    }
    async function loadGoals() {
        const r = await API.goals(S.target, S.content);
        if (r && r.ok) {
            S.goals = r.goals;
            S.fixes = r.fixes || {};
        }
    }
    async function setTarget(path) {
        S.target = path;
        store.set({ target: path });
        S.sel = {};
        S.custom = {};
        S.fixed = {};
        S.keys = null;
        S.backups = null;
        S.check = null;
        await Promise.all([loadConf(), loadGoals()]);
    }
    /* ------------------------------------------------------------- 路由 */
    async function route() {
        const h = (location.hash || '#/home').replace(/^#\/?/, '').split('/');
        S.view = h[0] || 'home';
        try {
            S.arg = decodeURIComponent(h[1] || '');
        }
        catch (e) {
            S.arg = h[1] || '';
        } // 畸形百分号转义不该击穿路由（issue #62）
        closeMenu();
        if (!panes())
            closeDrawer(); // 双栏里 mpv.conf 是停靠的一栏，切页不收起
        const ext = EXT.views[S.view];
        if (!S.target && S.view !== 'start' && !(ext && ext.noTarget)) {
            location.hash = '#/start';
            return;
        }
        // 双栏没有单独的主页：侧栏已经列出全部目标，直接打开第一个
        if (panes() && S.view === 'home') {
            location.replace('#/goal/' + (S.goals[0] ? S.goals[0].id : 'sharp'));
            return;
        }
        if (S.view === 'all' && (!S.all.items.length || !S.all.tags))
            await loadAll();
        if (S.view === 'check')
            await loadCheck();
        if (S.view === 'keys' && !S.keys)
            await loadKeys();
        if (S.view === 'backups')
            await loadBackups();
        if (ext && ext.load)
            await ext.load(S.arg);
        render(true);
    }
    /* ------------------------------------------------------------- 渲染 */
    function render(fresh) {
        const views = { start: viewStart, home: viewHome, goal: viewGoal, all: viewAll, check: viewCheck, keys: viewKeys, backups: viewBackups };
        const main = $('main');
        const ext = EXT.views[S.view];
        if (ext)
            views[S.view] = ext.render;
        const cls = { start: 'page', home: 'page home', goal: 'page goal', all: 'page narrow wide' }[S.view] ||
            (ext && ext.cls) || (views[S.view] ? 'page narrow' : 'page home');
        main.innerHTML = '<div class="' + cls + (fresh ? ' page-in' : '') + '">' + (views[S.view] || viewHome)() + '</div>';
        if (fresh)
            main.scrollTop = 0;
        renderFoot();
        renderTop();
        renderSide();
        if (panes() && !$('drawer').hidden)
            openDrawer(); // 停靠的 diff 跟着改动刷新
    }
    function renderSide() {
        const on = panes() && S.view !== 'start';
        document.body.classList.toggle('panes', on);
        const side = $('side');
        side.hidden = !on;
        if (!on)
            return;
        const here = (href) => (location.hash === href ? ' aria-current="page"' : '');
        const item = (href, icon, label, extra) => '<a href="' + href + '"' + here(href) + '>' + svg(icon, 17, 1.9) +
            '<span class="grow">' + esc(label) + '</span>' + (extra || '') + '</a>';
        const nFix = Object.keys(S.fixed).length;
        side.setAttribute('aria-label', L('side.aria'));
        side.innerHTML = '<div class="sec-title">' + esc(L('side.improve')) + '</div>' +
            S.goals.map((g) => item('#/goal/' + g.id, g.id, g.title, picked(g) ? '<span class="pending-dot"></span>' : '')).join('') +
            '<div class="sec-title">' + esc(L('side.tools')) + '</div>' +
            item('#/check', 'check', L('check.tile'), nFix ? '<span class="count">' + nFix + '</span>' : '') +
            extTools().map((t) => item('#/' + t.name, t.name, L(t.label))).join('') +
            item('#/keys', 'keys', L('keys.tile')) + item('#/backups', 'backups', L('bk.h1')) + item('#/all', 'all', L('all.h1'));
    }
    /** 双栏目标页下方：选中的那项具体会写哪些键（现在的值 → 保存后的值）。 */
    function writesBlock(g) {
        const o = picked(g);
        const head = '<div class="sec-title">' + esc(L('writes.h')) + '</div>';
        if (!o)
            return '<div class="writes">' + head + '<div class="list"><div class="empty">' + esc(L('writes.none')) + '</div></div></div>';
        const now = (k) => (k === 'glsl-shaders' ? (S.conf.shaders || []).join(';') : unq(S.conf.values[k])) || '—';
        const row = (k, after) => '<div class="w-row"><code data-no-i18n>' + esc(k) + '</code><code class="w-now" data-no-i18n title="' + esc(now(k)) + '">' +
            esc(now(k)) + '</code><code class="w-after" data-no-i18n title="' + esc(after) + '">' + esc(after) + '</code></div>';
        return '<div class="writes">' + head + '<div class="list"><div class="w-row w-head"><span>' + esc(L('writes.key')) + '</span><span>' +
            esc(L('writes.now')) + '</span><span>' + esc(L('writes.after')) + '</span></div>' +
            Object.keys(o.values).map((k) => row(k, unq(o.values[k]))).join('') +
            // 要注释掉的键只在文件里真有这一行时才列（没有就什么也不会发生）
            o.disable.filter((k) => !(k in o.values) && now(k) !== '—').map((k) => row(k, L('writes.off'))).join('') + '</div></div>';
    }
    function renderTop() {
        const pill = $('targetPill');
        pill.hidden = !S.target || S.view === 'start';
        $('targetPath').textContent = S.target ? confPath() : '';
        $('targetPath').title = S.target;
        // 三态切换：按钮显示「下一个语言」的名字，德语下也能看懂。
        const nextLang = I18N.next();
        $('langBtn').textContent = nextLang === 'zh-CN' ? '中文'
            : nextLang === 'de' ? 'Deutsch' : 'English';
        $('layoutBtn').textContent = L(panes() ? 'menu.panesOff' : 'menu.panesOn');
    }
    const backLink = () => '<a class="back" href="#/home">' + svg('back', 18, 2) + esc(L('allGoals')) + '</a>';
    const picked = (g) => { const o = g.options.find((x) => x.id === S.sel[g.id]); return o && o.id !== 'leave' ? o : null; };
    // 主页：四个目标是主角（带效果小图的大卡片）；体检 / 快捷键 / 全部设置退成下面一排次要按钮
    function viewHome() {
        const card = (g) => {
            const o = picked(g);
            return '<a class="gcard' + (o ? ' on' : '') + '" href="#/goal/' + g.id + '"><span class="art">' + art(g.id) +
                (o ? '<span class="badge">' + esc(o.label) + '</span>' : '') + '</span><span class="body"><b>' + esc(g.title) + '</b><span>' + esc(g.tile) + '</span></span></a>';
        };
        const nFix = Object.keys(S.fixed).length;
        const tool = (href, icon, label, extra) => '<a class="pill" href="' + href + '">' + svg(icon, 18) + esc(label) + (extra || '') + '</a>';
        return '<h1>' + esc(L('home.h1')) + '</h1><p class="lede">' + esc(L('home.sub')) + '</p>' +
            '<div class="goals">' + S.goals.map(card).join('') + '</div><div class="tools">' +
            tool('#/check', 'check', L('check.tile'), nFix ? '<span class="badge">' + esc(Ln('check.badge', nFix)) + '</span>' : '') +
            extTools().map((t) => tool('#/' + t.name, t.name, L(t.label))).join('') +
            tool('#/keys', 'keys', L('keys.tile')) + tool('#/all', 'all', L('all.h1')) + '</div>';
    }
    function viewGoal() {
        const g = S.goals.find((x) => x.id === S.arg);
        if (!g)
            return backLink() + '<p class="lede">' + esc(L('goal.missing')) + '</p>';
        const cur = S.sel[g.id] || 'leave';
        const now = inUseId(g);
        const content = g.has_content
            ? '<div class="row-label"><span>' + esc(L('goal.watching')) + '</span><span class="seg">' +
                ['anime', 'live'].map((c) => '<button type="button" data-act="content" data-arg="' + c + '" aria-pressed="' + (S.content === c) + '">' +
                    esc(L('goal.' + c)) + '</button>').join('') + '</span></div>' : '';
        const choice = (o) => '<button type="button" class="choice" data-act="pick" data-arg="' + g.id + ':' + o.id + '" aria-pressed="' + (cur === o.id) + '"' +
            (o.available ? '' : ' disabled') + '><span class="dot"></span><span class="txt"><b>' + esc(o.label) +
            (now === o.id ? '<span class="now">' + esc(L('goal.inUse')) + '</span>' : '') + '</b><span>' + esc(o.desc) + '</span>' +
            (o.note ? '<span class="note">' + esc(o.note) + '</span>' : '') + '</span><span class="cost' + (o.heavy ? ' heavy' : '') + '">' + esc(o.cost) + '</span></button>';
        const o = picked(g);
        return '<div class="goal-wrap"><figure class="art-big"><div class="art">' + art(g.id, true) +
            (o ? '<span class="badge">' + esc(o.label) + '</span>' : '') + '</div><figcaption>' + esc(L('goal.art')) + '</figcaption></figure>' +
            '<div class="goal-side">' + backLink() + '<h1>' + esc(g.title) + '</h1><p class="lede">' + esc(g.sub) + '</p>' + content +
            '<div class="choices">' + g.options.map(choice).join('') + '</div>' +
            (panes() ? writesBlock(g) : '') +
            '<p class="foot-note">' + esc(L('goal.finer')) + ' <a href="#/all">' + esc(L('goal.allLink')) + '</a></p></div></div>';
    }
    /* ---- 全部设置：后端 813 项选项库，按需分页搜索 ---- */
    async function loadAll() {
        const seq = ++S.all.loadSeq;
        if (!S.all.tags) {
            const t = await API.get('/api/tags');
            if (seq !== S.all.loadSeq)
                return seq;
            S.all.tags = t && t.ok ? t.tags || {} : {};
        }
        if (S.all.tag) {
            // 我的分组按键筛：选项库一次最多给 300 条，拉齐一次缓存起来，本地筛
            if (!S.all.every) {
                S.all.every = [];
                for (let off = 0;; off += 300) {
                    const p = await API.dbOptions({ offset: off, limit: 300 });
                    if (seq !== S.all.loadSeq)
                        return seq;
                    if (!p || !p.ok)
                        break;
                    S.all.every = S.all.every.concat(p.items || []);
                    if (S.all.every.length >= (p.total || 0) || !(p.items || []).length)
                        break;
                }
            }
            const q = S.all.q.toLowerCase();
            S.all.items = S.all.every.filter((it) => S.all.tags[it.key] === S.all.tag &&
                (!q || (it.key + ' ' + (it.label || '') + ' ' + (it.desc || '')).toLowerCase().indexOf(q) >= 0));
            S.all.total = S.all.items.length;
            return seq;
        }
        const r = await API.dbOptions({ q: S.all.q, group: S.all.group, offset: 0, limit: 60 });
        if (seq !== S.all.loadSeq)
            return seq;
        if (r && r.ok) {
            S.all.items = r.items || [];
            S.all.groups = r.groups || [];
            S.all.total = r.total || 0;
        }
        return seq;
    }
    function viewAll() {
        return backLink() + '<h1>' + esc(L('all.h1')) + '</h1>' +
            '<label class="sr" for="allQ">' + esc(L('all.search')) + '</label>' +
            '<input id="allQ" class="search" type="search" value="' + esc(S.all.q) + '" placeholder="' + esc(L('all.ph')) + '" autocomplete="off">' +
            '<div class="chips">' + [''].concat(S.all.groups).map((g) => '<button type="button" data-act="group" data-arg="' + esc(g) + '" aria-pressed="' + (!S.all.tag && S.all.group === g) + '">' + esc(g ? grp(g) : L('all.every')) + '</button>').join('') +
            '</div><div class="chips"><span class="muted">' + esc(L('all.mine')) + '</span>' + TAGS.map((t) => {
            const n = Object.keys(S.all.tags || {}).filter((k) => S.all.tags[k] === t).length;
            return '<button type="button" data-act="tag" data-arg="' + t + '" aria-pressed="' + (S.all.tag === t) + '">' + esc(L('tag.' + t)) +
                (n ? ' <b>' + n + '</b>' : '') + '</button>';
        }).join('') + '</div>' + addRow() + '<div id="allList">' + allList() + '</div>';
    }
    // 我的分组：固定四组（后端 /api/tags 只认这四个 id）
    const TAGS = ['common', 'quality', 'performance', 'subtitle'];
    /** 选项库里没有的键：自己填键和值，和其它改动一起保存（旧版完全体的「单条写入」）。 */
    function addRow() {
        // 当前列表里看不到的改动都列在这里，免得改了却找不到、也删不掉
        const extra = Object.keys(S.custom).filter((k) => !S.all.items.some((it) => it.key === k));
        return '<details class="fold"' + (extra.length ? ' open' : '') + '><summary>' + esc(L('all.addH')) + '</summary><p class="muted">' + esc(L('all.addSub')) + '</p>' +
            extra.map((k) => '<div class="sh-row"><span class="txt"><code data-no-i18n>' + esc(k + ' = ' + S.custom[k]) + '</code></span>' +
                '<button type="button" class="ghost" data-act="all-unadd" data-arg="' + esc(k) + '">' + esc(L('sh.remove')) + '</button></div>').join('') +
            '<div class="row-label"><label class="sr" for="allNewKey">' + esc(L('all.addKey')) + '</label><input id="allNewKey" class="search" placeholder="' +
            esc(L('all.addKey')) + '" value="' + esc(S.all.newKey) + '" autocomplete="off" spellcheck="false"><label class="sr" for="allNewVal">' + esc(L('all.addVal')) +
            '</label><input id="allNewVal" class="search" placeholder="' + esc(L('all.addVal')) + '" value="' + esc(S.all.newVal) + '" autocomplete="off" spellcheck="false">' +
            '<button type="button" class="btn" data-act="all-add">' + esc(L('all.add')) + '</button></div></details>';
    }
    function allList() {
        if (!S.all.items.length)
            return '<div class="list"><div class="empty">' + esc(L('all.none')) + '</div></div>';
        const row = (it) => {
            const key = it.key;
            const changed = Object.prototype.hasOwnProperty.call(S.custom, key);
            const cur = changed ? S.custom[key] : unq(S.conf.values[key]);
            const opts = (it.options && it.options.length ? it.options : (it.suggest || [])).map(String);
            const id = 'opt-' + key;
            let ctl;
            if (opts.length) {
                const list = opts.indexOf(cur) < 0 && cur ? [cur].concat(opts) : opts;
                ctl = '<select id="' + esc(id) + '" data-key="' + esc(key) + '"><option value="">' + esc(L('all.default')) + '</option>' +
                    list.map((v) => '<option' + (v === cur ? ' selected' : '') + ' value="' + esc(v) + '">' + esc(v) + '</option>').join('') + '</select>';
            }
            else {
                ctl = '<input id="' + esc(id) + '" data-key="' + esc(key) + '" value="' + esc(cur) + '" placeholder="' + esc(it.default || L('all.default')) + '">';
            }
            const name = it.label && it.label !== key ? it.label : key;
            const tag = (S.all.tags || {})[key] || '';
            const tagSel = '<label class="sr" for="tag-' + esc(key) + '">' + esc(L('all.tagFor', { name })) + '</label><select class="tag-sel" id="tag-' + esc(key) +
                '" data-tag-key="' + esc(key) + '"><option value="">' + esc(L('all.noTag')) + '</option>' +
                TAGS.map((t) => '<option value="' + t + '"' + (t === tag ? ' selected' : '') + '>' + esc(L('tag.' + t)) + '</option>').join('') + '</select>';
            return '<div class="opt-row' + (changed ? ' changed' : '') + '"><div class="txt"><b>' + esc(name) + (name !== key ? '<code data-no-i18n>' + esc(key) + '</code>' : '') + '</b><span>' +
                esc(String(it.desc || '').replace(/。/g, ' ')) + '</span></div><label class="sr" for="' + esc(id) + '">' + esc(name) + '</label>' + ctl + tagSel + '</div>';
        };
        return '<div class="list">' + S.all.items.map(row).join('') + '</div><p class="foot-note">' +
            esc(L('all.count', { n: S.all.items.length, total: S.all.total })) + '</p>';
    }
    /* ---- 体检 ---- */
    async function loadCheck() {
        await loadConf();
        if (!S.conf.raw || !S.conf.raw.trim()) {
            S.check = { empty: true, list: [] };
            return;
        }
        const r = await API.analyze(S.conf.raw);
        S.check = { list: r && r.ok ? (r.conflicts || []) : [], unknown: S.conf.unknown_keys || [] };
    }
    function viewCheck() {
        const c = S.check || { list: [] };
        if (c.empty)
            return backLink() + '<h1>' + esc(L('check.emptyH')) + '</h1><p class="lede">' + esc(L('check.emptySub')) + '</p>';
        const items = c.list.slice();
        if (c.unknown && c.unknown.length) {
            items.push({ id: '_unknown', level: 'info', title: L('check.unknownT'), detail: L('check.unknownD'), fix: '', keys: c.unknown });
        }
        const problems = items.filter((i) => i.level !== 'info' && !S.fixed[i.id]).length;
        const tips = items.filter((i) => i.level === 'info' && !S.fixed[i.id]).length;
        const head = !items.length ? L('check.allClear') : problems ? Ln('check.problems', problems) : Ln('check.tipsOnly', tips);
        const card = (i) => {
            const fixable = !!S.fixes[i.id], done = !!S.fixed[i.id];
            return '<div class="issue' + (done ? ' fixed' : '') + '"><span class="tag ' + (i.level === 'info' ? 'tip">' + esc(L('check.tip')) : 'problem">' + esc(L('check.problem'))) +
                '</span><div class="txt"><b>' + esc(i.title) + '</b><span>' + esc(i.detail) + '</span>' + (i.fix ? '<span>' + esc(i.fix) + '</span>' : '') +
                (i.keys && i.keys.length ? '<code data-no-i18n>' + esc(i.keys.join(' · ')) + '</code>' : '') + '</div>' +
                (done ? '<span class="will-fix">' + svg('ok', 16, 2.4) + esc(L('check.willFix')) + '</span>'
                    : fixable ? '<button type="button" class="btn" data-act="fix" data-arg="' + esc(i.id) + '">' + esc(L('check.fix')) + '</button>' : '') + '</div>';
        };
        return backLink() + '<h1>' + esc(head) + '</h1><p class="lede">' + esc(L('check.sub')) + '</p>' +
            '<div class="choices">' + items.map(card).join('') + '</div>' +
            '<p class="foot-note">' + esc(L('check.experts')) + ' <a href="#/report">' + esc(L('check.expertsLink')) + '</a></p>';
    }
    /* ---- 快捷键 ---- */
    async function loadKeys() {
        const r = await API.keys(S.target);
        S.keys = r && r.ok ? r : { files: [], effective: [] };
        S.keyEdits = {};
        S.capture = null;
        S.clash = null;
    }
    function keyRows() {
        const k = S.keys || {};
        const file = (k.files || []).find((f) => f.path === k.main);
        return file ? file.rows : [];
    }
    /** 绑定行的「人话」：命令里 # 后面的说明（mpv-lazy / uosc 的写法），没有就用命令本身。 */
    function actionOf(row) {
        const cmd = String(row.cmd || '');
        const i = cmd.indexOf('#');
        const label = (row.comment || (i >= 0 ? cmd.slice(i + 1) : '')).replace(/^[!\s]+/, '').trim();
        return { label: label || cmd.trim(), cmd: (i >= 0 ? cmd.slice(0, i) : cmd).trim() };
    }
    function viewKeys() {
        const rows = keyRows().map((r, i) => ({ r, i })).filter((x) => x.r.kind === 'bind' && x.r.enabled && x.r.key);
        const q = (S.keysQ || '').toLowerCase();
        const shown = rows.filter((x) => !q || (x.r.key + ' ' + x.r.cmd + ' ' + (x.r.comment || '')).toLowerCase().indexOf(q) >= 0);
        const line = (x) => {
            const a = actionOf(x.r), key = S.keyEdits[x.i] || x.r.key, changed = S.keyEdits[x.i] && S.keyEdits[x.i] !== x.r.key;
            const capturing = S.capture === x.i;
            const clash = S.clash && S.clash.i === x.i ? S.clash : null;
            return '<div class="key-row' + (changed ? ' changed' : '') + '"><div class="line"><span class="act"><span>' + esc(a.label) + '</span>' +
                (a.label !== a.cmd ? '<code data-no-i18n>' + esc(a.cmd) + '</code>' : '') + '</span>' +
                (capturing ? '<button type="button" class="capture" id="capture" data-act="capture-cancel">' + esc(L('keys.press')) + '</button>' +
                    '<button type="button" class="ghost" data-act="capture-cancel">' + esc(L('cancel')) + '</button>'
                    : '<kbd data-no-i18n>' + esc(key) + '</kbd><button type="button" class="ghost" data-act="capture" data-arg="' + x.i + '">' + esc(L('keys.change')) + '</button>') +
                '</div>' + (clash ? '<div class="clash"><span>' + esc(L('keys.clash', { key: clash.key, action: clash.label })) + '</span>' +
                '<button type="button" class="btn" data-act="swap">' + esc(L('keys.swap')) + '</button><button type="button" class="ghost" data-act="capture-cancel">' + esc(L('keys.keepOld')) + '</button></div>' : '') +
                '</div>';
        };
        const where = S.keys && S.keys.needs_promote ? L('keys.wherePromote', { name: S.keys.promote_name || 'input-user.conf' })
            : L('keys.where', { name: (S.keys && S.keys.main ? S.keys.main.split(/[\\/]/).pop() : 'input.conf') });
        return backLink() + '<h1>' + esc(L('keys.h1')) + '</h1><p class="lede">' + esc(L('keys.sub')) + '</p>' +
            '<label class="sr" for="keysQ">' + esc(L('keys.search')) + '</label><input id="keysQ" class="search" type="search" value="' + esc(S.keysQ || '') +
            '" placeholder="' + esc(L('keys.ph')) + '" autocomplete="off">' +
            '<div class="sec-title">' + esc(L('keys.yours', { n: rows.length })) + '</div>' +
            '<div class="list" id="keyList">' + (shown.length ? shown.map(line).join('') : '<div class="empty">' + esc(rows.length ? L('keys.noMatch') : L('keys.noFile')) + '</div>') + '</div>' +
            '<p class="foot-note">' + esc(where) + '</p>';
    }
    /** KeyboardEvent → mpv 键名（input.conf 写法）。 */
    function mpvKey(e) {
        const named = { ' ': 'SPACE', Enter: 'ENTER', Escape: 'ESC', Tab: 'TAB', Backspace: 'BS', Delete: 'DEL', Insert: 'INS',
            ArrowLeft: 'LEFT', ArrowRight: 'RIGHT', ArrowUp: 'UP', ArrowDown: 'DOWN', Home: 'HOME', End: 'END', PageUp: 'PGUP', PageDown: 'PGDWN' };
        if (['Shift', 'Control', 'Alt', 'Meta'].indexOf(e.key) >= 0)
            return '';
        let k = named[e.key] || (/^F\d{1,2}$/.test(e.key) ? e.key : e.key.length === 1 ? e.key : '');
        if (!k)
            return '';
        const mods = [];
        if (e.ctrlKey)
            mods.push('Ctrl');
        if (e.altKey)
            mods.push('Alt');
        if (e.metaKey)
            mods.push('Meta');
        // 字母大小写已经表达了 Shift；只有命名键才需要写 Shift+
        if (e.shiftKey && named[e.key])
            mods.push('Shift');
        return mods.concat([k]).join('+');
    }
    function takeKey(key) {
        const i = S.capture;
        const rows = keyRows();
        const other = rows.findIndex((r, j) => j !== i && r.kind === 'bind' && r.enabled && (S.keyEdits[j] || r.key).toLowerCase() === key.toLowerCase());
        if (other >= 0) {
            S.clash = { i, other, key, label: actionOf(rows[other]).label };
        }
        else {
            S.keyEdits[i] = key;
            S.capture = null;
            S.clash = null;
        }
        S.capture = null;
        render();
    }
    /* ---- 备份 ---- */
    async function loadBackups() {
        const r = await API.backups(S.target);
        S.backups = r && r.ok ? r.backups : [];
        S.openBk = null;
        S.confirmBk = null;
    }
    function when(sec) {
        const d = new Date(sec * 1000);
        try {
            return d.toLocaleString(I18N.lang() === 'en' ? 'en' : 'zh-CN', { dateStyle: 'medium', timeStyle: 'medium' });
        }
        catch (e) {
            return d.toLocaleString();
        }
    }
    function viewBackups() {
        const list = S.backups || [];
        const card = (b, i) => {
            const open = S.openBk === i, confirm = S.confirmBk === i;
            return '<div class="bk"><div class="line"><div class="txt"><b>' + esc(when(b.mtime)) + '</b><span class="muted" data-no-i18n>' + esc(b.orig) + '</span></div>' +
                '<button type="button" class="ghost" data-act="bk-open" data-arg="' + i + '" aria-expanded="' + open + '">' + esc(open ? L('bk.hide') : L('bk.show')) + '</button>' +
                (confirm ? '' : '<button type="button" class="btn" data-act="bk-ask" data-arg="' + i + '">' + esc(L('bk.restore')) + '</button>') + '</div>' +
                (open ? '<div class="code">' + (S.bkText[b.path] || esc(L('loading'))) + '</div>' : '') +
                (confirm ? '<div class="confirm"><span>' + esc(L('bk.confirm')) + '</span><button type="button" class="btn primary" data-act="bk-do" data-arg="' + i + '">' +
                    esc(L('bk.restore')) + '</button><button type="button" class="ghost" data-act="bk-cancel">' + esc(L('cancel')) + '</button></div>' : '') + '</div>';
        };
        return backLink() + '<h1>' + esc(L('bk.h1')) + '</h1><p class="lede">' + esc(L('bk.sub')) + '</p>' +
            '<div class="choices">' + (list.length ? list.map(card).join('') : '<div class="list"><div class="empty">' + esc(L('bk.none')) + '</div></div>') + '</div>';
    }
    /** 备份与当前文件的行差：还原会带回哪些行（+）、去掉哪些行（-）。 */
    async function bkDiff(b) {
        const [old, cur] = await Promise.all([API.rawRead(b.path), API.rawRead(S.target + sep(S.target) + b.orig)]);
        const lines = (r) => (r && r.ok ? String(r.text || '') : '').split(/\r?\n/).filter((x) => x.trim());
        const a = lines(old), c = lines(cur);
        const add = a.filter((x) => c.indexOf(x) < 0), del = c.filter((x) => a.indexOf(x) < 0);
        if (!old || !old.ok)
            return '<span class="dim">' + esc((old && old.detail) || L('bk.unreadable')) + '</span>';
        if (!add.length && !del.length)
            return '<span class="dim">' + esc(L('bk.same')) + '</span>';
        return '<span class="dim">' + esc(L('bk.diffHint')) + '</span>\n' +
            add.map((x) => '<span class="add">+ ' + esc(x) + '</span>').concat(del.map((x) => '<span class="del">- ' + esc(x) + '</span>')).join('\n');
    }
    /* ---- 首次运行 / 更换目标 ---- */
    function viewStart() {
        const list = S.candidates;
        const choice = (d) => '<button type="button" class="choice" data-act="cand" data-arg="' + esc(d.path) + '" aria-pressed="' + (S.pick === d.path) + '">' +
            '<span class="dot"></span><span class="txt"><b data-no-i18n>' + esc(d.path) + '</b><span>' + esc(d.source || '') + '</span></span>' +
            (d.lazy ? '<span class="cost">' + esc(L('start.recommended')) + '</span>' : '') + '</button>';
        return '<h1>' + esc(L('start.h1')) + '</h1><p class="lede">' + esc(list.length ? L('start.sub') : L('start.none')) + '</p>' +
            '<div class="choices">' + list.map(choice).join('') + '</div>' +
            '<div class="row-label" style="margin-top:16px"><label class="sr" for="startPath">' + esc(L('start.other')) + '</label>' +
            '<input id="startPath" class="search" placeholder="' + esc(L('start.otherPh')) + '" value="' + esc(S.pick && !list.some((d) => d.path === S.pick) ? S.pick : '') + '">' +
            '<button type="button" class="btn" data-act="browse"' + (S.picking ? ' disabled' : '') + '>' + esc(L('start.browse')) + '</button></div>' +
            (S.picking ? '<p class="muted" role="status">' + esc(L('start.picking')) + '</p>' : '') +
            '<div class="row-label"><button type="button" class="btn primary" data-act="start-go"' + (S.pick ? '' : ' disabled') + '>' + esc(L('start.go')) + '</button>' +
            '<span class="muted">' + esc(L('start.later')) + '</span></div>' +
            '<p class="foot-note">' + esc(L('start.noMpv')) + ' <a href="#/downloads">' + esc(L('start.getLazy')) + '</a></p>';
    }
    /* ------------------------------------------------------------- 底栏 / 抽屉 / 提示 */
    function renderFoot() {
        const foot = $('foot');
        if (S.view === 'start' || S.view === 'backups') {
            foot.innerHTML = '';
            return;
        }
        const ext = EXT.views[S.view];
        if (ext && ext.foot !== undefined) {
            foot.innerHTML = ext.foot ? ext.foot() : '';
            return;
        }
        if (S.view === 'keys') {
            const n = Object.keys(S.keyEdits).filter((i) => S.keyEdits[i] !== keyRows()[i].key).length;
            foot.innerHTML = '<span' + (n ? '' : ' class="muted"') + '>' + esc(n ? Ln('keys.changed', n) : L('noChanges')) + '</span><span class="grow"></span>' +
                '<button type="button" class="btn primary" data-act="keys-save"' + (n ? '' : ' disabled') + '>' + esc(L('save')) + '</button>';
            return;
        }
        const p = pending();
        foot.innerHTML = (p.count ? '<span class="pending-dot"></span><b>' + esc(Ln('changes', p.count)) + '</b>' : '<span class="muted">' + esc(L('noChanges')) + '</span>') +
            '<span class="grow"></span><button type="button" class="btn outline" data-act="drawer">' + esc(L('viewConf')) + '</button>' +
            '<button type="button" class="btn primary" data-act="save"' + (p.count ? '' : ' disabled') + '>' + esc(L('save')) + '</button>';
    }
    async function openDrawer() {
        const d = $('drawer');
        d.hidden = false;
        d.innerHTML = '<div class="row-label" style="margin:0"><b>mpv.conf</b><span class="muted">' + esc(L('drawer.what')) + '</span><span class="grow"></span>' +
            '<button type="button" class="ghost" data-act="drawer-close" aria-label="' + esc(L('close')) + '">✕</button></div><div class="code" id="drawerCode">' + esc(L('loading')) + '</div>';
        const p = pending();
        const code = $('drawerCode');
        if (!p.count) {
            code.innerHTML = '<span class="dim">' + esc(L('drawer.nothing')) + '</span>';
            return;
        }
        const r = await API.configPreview(payload(p));
        if (!r || !r.ok) {
            code.innerHTML = '<span class="del">' + esc((r && r.detail) || L('error')) + '</span>';
            return;
        }
        // 只列真正的选项行：空行和工具自己的抬头块（# ### …）对用户没有信息
        const lines = String(r.unified || '').split('\n')
            .filter((x) => /^[+-](?![+-])/.test(x))
            .map((x) => [x[0], x.slice(1).trim()])
            .filter((x) => x[1] && !(x[0] === '+' && /^#\s*(#|由 MPV Config Builder|Written by MPV Config Builder)/.test(x[1])));
        code.innerHTML = '<span class="dim">' + esc(L('drawer.keep')) + '</span>\n' + (lines.length
            ? lines.map((x) => '<span class="' + (x[0] === '+' ? 'add' : 'del') + '">' + esc(x[0] + ' ' + x[1]) + '</span>').join('\n')
            : '<span class="dim">' + esc(L('drawer.same')) + '</span>');
    }
    function closeDrawer() { $('drawer').hidden = true; }
    let toastTimer = null;
    function toast(text, opts) {
        const t = $('toast');
        t.className = 'toast' + (opts && opts.err ? ' err' : '');
        t.innerHTML = (opts && opts.err ? '' : svg('ok', 18, 2.2)) + '<span>' + esc(text) + '</span>' +
            (opts && opts.undo ? '<button type="button" data-act="undo">' + esc(L('undo')) + '</button>' : '');
        t.hidden = false;
        clearTimeout(toastTimer);
        const hide = () => { if (!t.matches(':hover'))
            t.hidden = true;
        else
            toastTimer = setTimeout(hide, 2000); };
        toastTimer = setTimeout(hide, opts && opts.undo ? 10000 : 5000);
    }
    function closeMenu() { $('menu').hidden = true; $('menuBtn').setAttribute('aria-expanded', 'false'); }
    /* ------------------------------------------------------------- 动作 */
    let saveBusy = false;
    async function save() {
        if (saveBusy)
            return; // 并发写锁：连点保存 / 连按 Ctrl+S 只写一次
        const p = pending();
        if (!p.count)
            return;
        saveBusy = true;
        try {
            const r = await API.configApply(payload(p));
            if (!r || !r.ok) {
                toast((r && r.detail) || L('error'), { err: true });
                return;
            }
            S.lastBackup = (r.backups || [])[0] || null;
            S.sel = {};
            S.custom = {};
            S.fixed = {};
            EXT.saved.forEach((fn) => fn());
            closeDrawer();
            await loadConf();
            if (S.view === 'check')
                await loadCheck();
            render();
            toast(L('saved'), { undo: !!S.lastBackup });
        }
        finally {
            saveBusy = false;
        }
    }
    async function undo() {
        if (!S.lastBackup)
            return;
        const r = await API.restore(S.lastBackup);
        $('toast').hidden = true;
        if (!r || !r.ok) {
            toast((r && r.detail) || L('error'), { err: true });
            return;
        }
        S.lastBackup = null;
        await loadConf();
        if (S.view === 'check')
            await loadCheck();
        render();
        toast(L('undone'));
    }
    async function saveKeys() {
        const rows = keyRows().map((r, i) => (S.keyEdits[i] ? Object.assign({}, r, { key: S.keyEdits[i] }) : r));
        const r = S.keys.needs_promote
            ? await API.keysPromote({ target: S.target, rows })
            : await API.keysSave({ path: S.keys.main, rows });
        if (!r || !r.ok) {
            toast((r && r.detail) || L('error'), { err: true });
            return;
        }
        S.keys = null;
        await loadKeys();
        render();
        toast(L('keys.saved'));
    }
    const ACT = {
        pick(arg) { const [g, o] = arg.split(':'); S.sel[g] = o; render(); },
        async content(arg) { S.content = arg; await loadGoals(); render(); },
        fix(arg) { S.fixed[arg] = true; render(); },
        async group(arg) { S.all.group = arg; S.all.tag = ''; await loadAll(); render(); },
        async tag(arg) { S.all.tag = S.all.tag === arg ? '' : arg; await loadAll(); render(); },
        'all-add'() {
            const k = S.all.newKey.trim().replace(/^--/, ''), v = S.all.newVal.trim();
            if (!/^[a-z0-9][a-z0-9-]*$/i.test(k)) {
                toast(L('all.badKey'), { err: true });
                return;
            }
            S.custom[k] = v || 'yes';
            S.all.newKey = '';
            S.all.newVal = '';
            render();
        },
        'all-unadd'(k) { delete S.custom[k]; render(); },
        drawer() { if ($('drawer').hidden)
            openDrawer();
        else
            closeDrawer(); },
        'drawer-close': closeDrawer,
        save, undo,
        capture(arg) { S.capture = +arg; S.clash = null; render(); const c = $('capture'); if (c)
            c.focus(); },
        'capture-cancel'() { S.capture = null; S.clash = null; render(); },
        swap() {
            const c = S.clash, rows = keyRows();
            S.keyEdits[c.other] = S.keyEdits[c.i] || rows[c.i].key;
            S.keyEdits[c.i] = c.key;
            S.clash = null;
            render();
        },
        'keys-save': saveKeys,
        async 'bk-open'(arg) {
            const i = +arg, b = S.backups[i];
            S.openBk = S.openBk === i ? null : i;
            render();
            if (S.openBk === i && !S.bkText[b.path]) {
                S.bkText[b.path] = await bkDiff(b);
                render();
            }
        },
        'bk-ask'(arg) { S.confirmBk = +arg; render(); },
        'bk-cancel'() { S.confirmBk = null; render(); },
        async 'bk-do'(arg) {
            const b = S.backups[+arg];
            const r = await API.restore(b.path);
            if (!r || !r.ok) {
                toast((r && r.detail) || L('error'), { err: true });
                return;
            }
            S.bkText = {};
            await Promise.all([loadBackups(), loadConf()]);
            render();
            toast(L('bk.done', { when: when(b.mtime) }));
        },
        cand(arg) { S.pick = arg; render(); },
        async browse() {
            if (S.picking)
                return;
            S.picking = true;
            render();
            let r;
            try {
                r = await API.pickDir({ start: true, initial: S.pick || S.target });
                // 上限 120 次 × 300ms ≈ 36s，避免系统对话框卡住时前端死循环
                for (let i = 0; r && r.ok && !r.done && i < 120; i++) {
                    await new Promise((res) => setTimeout(res, 300));
                    r = await API.pickDir();
                }
                if (r && r.ok && !r.done) {
                    toast(L('start.bad'), { err: true });
                    return;
                }
                if (!r || !r.ok) {
                    toast((r && r.detail) || L('start.bad'), { err: true });
                    return;
                }
                if (r.path)
                    S.pick = r.path;
            }
            catch (e) {
                toast((e && e.message) || L('start.bad'), { err: true });
            }
            finally {
                S.picking = false;
                render();
            }
        },
        async 'start-go'() {
            if (!S.pick)
                return;
            const r = await API.backups(S.pick); // 后端顺带校验这个目录能不能用
            if (!r || !r.ok) {
                toast((r && r.detail) || L('start.bad'), { err: true });
                return;
            }
            await setTarget(r.target || S.pick);
            location.hash = '#/home';
        }
    };
    document.addEventListener('click', (e) => {
        const el = e.target.closest('[data-act]');
        if (el && !el.disabled && ACT[el.dataset.act]) {
            e.preventDefault();
            ACT[el.dataset.act](el.dataset.arg);
            return;
        }
        if (!e.target.closest('#menu, #menuBtn'))
            closeMenu();
    });
    document.addEventListener('input', (e) => {
        const t = e.target;
        if (EXT.inputs.some((fn) => fn(e)))
            return;
        if (t.id === 'allQ') {
            S.all.q = t.value;
            S.all.loadSeq++; // 输入即作废在途的旧查询
            clearTimeout(S.all.timer);
            S.all.timer = setTimeout(async () => {
                if (S.view !== 'all' || !$('allList'))
                    return;
                const seq = await loadAll();
                if (seq !== S.all.loadSeq || S.view !== 'all' || !$('allList'))
                    return;
                $('allList').innerHTML = allList();
            }, 200);
        }
        else if (t.id === 'allNewKey' || t.id === 'allNewVal') {
            S.all[t.id === 'allNewKey' ? 'newKey' : 'newVal'] = t.value;
        }
        else if (t.id === 'keysQ') {
            S.keysQ = t.value;
            const list = document.createElement('div');
            list.innerHTML = viewKeys();
            $('keyList').innerHTML = list.querySelector('#keyList').innerHTML;
        }
        else if (t.id === 'startPath') {
            S.pick = t.value.trim();
            const go = document.querySelector('[data-act="start-go"]');
            if (go)
                go.disabled = !S.pick;
            document.querySelectorAll('[data-act="cand"]').forEach((b) => b.setAttribute('aria-pressed', 'false'));
        }
    });
    document.addEventListener('change', async (e) => {
        const tk = e.target.dataset && e.target.dataset.tagKey;
        if (tk) { // 我的分组：立刻存（存在本机设置里，不碰 mpv.conf）
            const tags = Object.assign({}, S.all.tags);
            if (e.target.value)
                tags[tk] = e.target.value;
            else
                delete tags[tk];
            const r = await API.post('/api/tags/save', { tags });
            if (!r || !r.ok) {
                toast((r && r.detail) || L('error'), { err: true });
                return;
            }
            S.all.tags = r.tags || tags;
            if (S.all.tag)
                await loadAll();
            render();
            return;
        }
        const key = e.target.dataset && e.target.dataset.key;
        if (!key)
            return;
        const v = e.target.value.trim();
        if (v === '' || v === unq(S.conf.values[key]))
            delete S.custom[key];
        else
            S.custom[key] = v;
        const row = e.target.closest('.opt-row');
        if (row)
            row.classList.toggle('changed', Object.prototype.hasOwnProperty.call(S.custom, key));
        renderFoot();
    });
    // 只在「按新键」按钮获得焦点时接管键盘 —— 不是全局快捷键
    document.addEventListener('keydown', (e) => {
        if (S.capture == null || e.target.id !== 'capture')
            return;
        if (e.key === 'Escape' && !e.ctrlKey && !e.altKey && !e.shiftKey) {
            e.preventDefault();
            ACT['capture-cancel']();
            return;
        }
        const k = mpvKey(e);
        if (!k)
            return;
        e.preventDefault();
        takeKey(k);
    });
    $('menuBtn').addEventListener('click', () => {
        const m = $('menu');
        m.hidden = !m.hidden;
        $('menuBtn').setAttribute('aria-expanded', String(!m.hidden));
    });
    $('menu').addEventListener('click', (e) => { if (e.target.closest('a'))
        closeMenu(); });
    $('langBtn').addEventListener('click', () => I18N.setLang(I18N.next()));
    $('layoutBtn').addEventListener('click', () => {
        store.set({ layout: panes() ? '' : 'panes' });
        closeMenu();
        closeDrawer();
        route();
    });
    document.addEventListener('i18n:change', async () => {
        if (bootError) {
            showBootError(bootError);
            return;
        }
        await loadGoals();
        render();
    });
    window.addEventListener('hashchange', () => { route().catch((e) => { showBootError(e); }); });
    window.addEventListener('beforeunload', (e) => {
        if (pending().count || Object.keys(S.keyEdits).length) {
            e.preventDefault();
            e.returnValue = '';
        }
    });
    /* ------------------------------------------------------------- 启动 */
    let bootError = null;
    function bootText(key, fallback) {
        return (window.I18N ? I18N.t(key) : fallback);
    }
    /** 后端离线 / 初始化失败时必须在 #main 里给出可见面板与重试入口，不许白屏（issue #45）。 */
    function showBootError(err) {
        bootError = err || true;
        const main = $('main');
        if (!main)
            return;
        const msg = (err && (err.detail || err.message)) || '';
        const offline = bootText('status.offline', '后端没有响应：界面还在，但读不到配置');
        const lost = bootText('api.connLost', '后端连接中断：');
        const retry = bootText('status.retry', '重试');
        const unknown = bootText('api.unknownError', '未知错误');
        const hint = msg ? (msg.indexOf(lost) === 0 ? msg : lost + ' ' + msg) : lost + ' ' + unknown;
        main.innerHTML = '<div class="page narrow" role="alert">' +
            '<h1>' + esc(offline) + '</h1>' +
            '<p class="lede">' + esc(hint) + '</p>' +
            '<div class="row-label"><button type="button" class="btn primary" data-act="boot-retry">' + esc(retry) + '</button></div>' +
            '</div>';
        const foot = $('foot');
        if (foot)
            foot.innerHTML = '';
    }
    async function boot() {
        bootError = null;
        try {
            const st = await API.status();
            // API.invoke 已把传输失败归一化成 {ok:false, detail}，这里必须转成可见面板
            if (st && st.ok === false && !MPVCB.STATIC)
                throw st;
            S.status = st && st.version ? st : null;
            const saved = store.get().target;
            const found = (st && st.candidate_details || []).filter((d) => d.exists);
            S.candidates = found.map((d) => Object.assign({}, d, { lazy: st.lazy_pc && d.path === st.lazy_pc }));
            S.pick = saved || (st && st.lazy_pc) || '';
            const t = saved || (st && st.target) || '';
            if (t)
                await setTarget(t);
            else
                await loadGoals();
            await route();
        }
        catch (e) {
            showBootError(e);
        }
    }
    ACT['boot-retry'] = () => { boot(); };
    window.APPX = {
        S, L, Ln, $, svg, grp, unq, sep, confPath, store, when, backLink,
        render, renderFoot, toast, loadConf, setTarget, showBootError,
        /** 登记一个视图：{ render, load?(arg), cls?, acts?, input?(e) → 已处理返回 true, foot?() | null } */
        view(name, def) {
            EXT.views[name] = def;
            if (def.tool && def.tool.icon)
                ICON[name] = def.tool.icon;
            Object.assign(ACT, def.acts || {});
            if (def.input)
                EXT.inputs.push(def.input);
        },
        /** 登记待保存改动：fn() → { values, disable, count }；onSaved 在保存成功后清空它 */
        pending(fn, onSaved) { EXT.pend.push(fn); if (onSaved)
            EXT.saved.push(onSaved); }
    };
    // app-*.js 在本文件之后同步载入；DOMContentLoaded 时它们都已登记好
    if (document.readyState === 'loading')
        document.addEventListener('DOMContentLoaded', () => { boot(); });
    else
        boot();
})();
