/* 页面注入的全局对象与 DOM 上的私有钩子。
   这些名字不是 TS 代码声明的：i18n.js / Tauri INIT_SCRIPT / 老页面内联脚本
   会在运行时放好它们，所以只在 .d.ts 里登记形状，不生成任何 JS。 */

interface I18nApi {
  lang(): string;
  t(key: I18nKey, vars?: any): string;
  bindToggle(): void;
  setLang(lang?: string): void;
  next(): string;
}

interface Window {
  I18N?: I18nApi;
  __MPVCB_INVOKE__?: InvokeBridge;
  __TAURI_INTERNALS__?: TauriInternals;
  MPVCB: MpvcBridge;
  APPX?: any;
  __copied?: unknown;
  __infoClicked?: unknown;
}

/** i18n.js 在页面里用 const 定义；各脚本共享同一个全局词法作用域。 */
declare const I18N: I18nApi;

/** api.js 自己挂到 window 上的少量入口；其它脚本按裸名使用。 */
declare const MPVCB: MpvcBridge;

/** advanced.html / expert.html 的内联脚本提供；state.js 只检测后调用。 */
declare function setWriteMode(mode: string): void;

/* 老页面大量用 querySelector 后直接读 dataset / style / onclick：这里用 any
   重载收口，避免把每个调用点都改成非空断言（那样反而容易漏掉真正的空值）。 */
interface Document {
  _comboWired?: boolean;
  getElementById(id: string): any;
  querySelector(selector: string): any;
  querySelectorAll(selector: string): any;
}

interface Element {
  closest(selector: string): any;
  querySelector(selector: string): any;
  querySelectorAll(selector: string): any;
}

/** 历史脚本在元素上缓存的计时器 / 候选值；不进 DOM 标准库。 */
interface HTMLElement {
  _t?: ReturnType<typeof setTimeout> | null;
  _tick?: ReturnType<typeof setInterval> | null;
  _ackT?: ReturnType<typeof setTimeout> | null;
  _options?: any[];
  onfocusin?: ((ev: FocusEvent) => void) | null;
  onfocusout?: ((ev: FocusEvent) => void) | null;
}
