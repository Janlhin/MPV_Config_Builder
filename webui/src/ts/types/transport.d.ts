/* API 传输与 Tauri 桥的形状声明。
   HTTP 与 stdio 两条传输都归 API.invoke 管，页面只读 ApiResponse；
   stdio 的 {ok:false,error} 在 invoke 内部被归一化成 {ok:false,detail}。 */

type HttpMethod = 'GET' | 'POST';

interface ApiResponse {
  ok?: boolean;
  detail?: string;
  error?: string;
  data?: unknown;
  [key: string]: any;
}

interface ApiTransport {
  invoke(method: HttpMethod, url: string, body?: unknown): Promise<ApiResponse>;
  get(path: string): Promise<ApiResponse>;
  post(path: string, body?: unknown): Promise<ApiResponse>;
  [method: string]: any;
}

interface InvokeRequest {
  path: string;
  method: HttpMethod;
  query: Record<string, string>;
  body?: unknown;
}

/** Tauri INIT_SCRIPT 注入的 stdio 调用桥；浏览器里不存在。 */
type InvokeBridge = (request: InvokeRequest) => Promise<unknown>;

interface TauriInternals {
  invoke(command: string, args?: unknown): Promise<unknown>;
}

/** api.js 暴露给自动化与状态栏的少量入口。 */
interface MpvcBridge {
  ack(button: unknown): void;
  ping(...args: any[]): any;
  setChanges?(n: number | null, ...args: any[]): any;
  [key: string]: any;
}
