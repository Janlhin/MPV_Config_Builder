/* 「文档」视图（#/guide/<doc>），取代 guide.html。
 * ============================================================================
 * 后端 /api/guide 按语言渲染 docs/user/<lang>/ 里白名单内的 4 份文档；
 * 静态模式（没有后端）退回取原文纯文本，和旧页一样。没选文件夹也能打开（noTarget）。
 */
(function () {
  'use strict';
  const A = window.APPX;
  const { L } = A;
  const DOCS = ['guide', 'shaders', 'thanks', 'roadmap'];
  const FILES = { guide: 'getting-started.md', shaders: 'shader-guide.md', thanks: 'acknowledgments.md', roadmap: 'roadmap.md' };
  const X = { doc: 'guide', html: '', text: '', err: '', lang: '' };

  async function load(arg) {
    const doc = DOCS.indexOf(arg) >= 0 ? arg : 'guide';
    const lang = I18N.lang();
    if (doc === X.doc && lang === X.lang && (X.html || X.text)) return;
    X.doc = doc; X.lang = lang; X.html = X.text = X.err = '';
    if (window.MPVCB && MPVCB.STATIC) {
      X.text = await API.staticText('docs/user/' + (lang === 'en' ? 'en' : 'zh-CN') + '/' + FILES[doc]);
      if (!X.text) X.err = L('gd.missing');
      return;
    }
    const r = await API.guide(doc).catch(() => null);
    if (r && r.ok) X.html = r.html; else X.err = (r && r.detail) || L('error');
  }

  function render() {
    return A.backLink() + '<div class="chips">' + DOCS.map((d) => '<a class="chip-link" href="#/guide/' + d + '" aria-current="' + (d === X.doc ? 'page' : 'false') + '">' +
      esc(L('gd.' + d)) + '</a>').join('') + '</div>' +
      (X.err ? '<div class="list"><div class="empty">' + esc(X.err) + '</div></div>'
        : X.text ? '<div class="code" data-no-i18n>' + esc(X.text) + '</div>'
          : '<article class="doc" data-no-i18n>' + X.html + '</article>');   // 后端渲染的 Markdown（mdrender 只出白名单标签）
  }

  A.view('guide', { load, render, foot: null, cls: 'page narrow', noTarget: true });

  // 文档里的外链在新窗口开；切语言后换成另一种语言的文档
  document.addEventListener('click', (e) => {
    const a = e.target.closest && e.target.closest('article.doc a[href^="http"]');
    if (a) a.target = '_blank';
  }, true);
  document.addEventListener('i18n:change', async () => { if (A.S.view === 'guide') { await load(X.doc); A.render(); } });
})();
