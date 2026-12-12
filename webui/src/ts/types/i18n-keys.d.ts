/* I18N 词条键声明。
   词条本体在 webui/static/i18n.js（issue #14 会再加德语词条，这里不登记语言内容）。
   动态拼接的键（例如 'app.grp.' + g）用模板字面量覆盖；已知命名空间逐条列出，
   让拼写错误的固定键在 tsc 阶段就能被发现。 */

type I18nKey =
  | 'basic.modeHintCreate'
  | 'st.primaryApply' | 'st.primaryGenerate' | 'st.previewMerge' | 'st.previewCreate'
  | 'st.modeHintBlocked' | 'st.modeHintEdit' | 'st.readFirstTitle'
  | 'st.colorWarn'
  | 'undo.hint' | 'undo.action' | 'undo.fail' | 'undo.done'
  | 'api.connLost' | 'api.badResponse' | 'api.unknownError'
  | 'pick.targetPrompt'
  | 'nav.aria' | 'nav.here' | 'nav.analyze' | 'nav.analyzeTitle'
  | 'nav.keys' | 'nav.keysTitle' | 'nav.downloads' | 'nav.downloadsTitle'
  | 'gs.title' | 'gs.placeholder' | 'gs.close' | 'gs.hint' | 'gs.tip'
  | `win.${string}`
  | `app.${string}`
  | `ob.${string}`
  | (string & {});
