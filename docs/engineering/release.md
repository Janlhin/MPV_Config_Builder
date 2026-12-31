# Packaging and release

> Active engineering note. Archived source: `docs/_archive/legacy-governance-2026-11-25/docs/打包与发布.md`.
> This copy is maintained; the archive is historical.

> 本文承接原 `README.txt` 的「跑测试 / 打包发布」详版（T10，2026-11-08：
> README 收敛为中英双版简介，操作细节移入 docs/）。顺序不能颠倒。

## 跑测试 / 发布前自检

```
python -m unittest discover -s tests -t .
python tools\verify.py docs     # 文档数字对不对
python tools\verify.py          # 发布前一次跑完（加 --offline 跳过联网检查）
```

⚠ `tests\__init__.py` 是 0 字节但**必须留着**，删了测试跑不起来。

`verify.py` 的子命令用 `python tools\verify.py help` 查全；常用的是
`all`（发布前自检）/ `precommit`（提交门禁）/ `commitmsg`（提交信息门禁）/
`layout` / `stack` / `docs` / `i18n` / `status` / `ctxmenu` / `hotkeys` / `motion` /
`topnav` / `stdio` / `presets` / `ui` / `tauri` / `pack` / `conflicts`。

## 打包发布（顺序不能颠倒）

### ① 打后端（外壳要把它 spawn 起来，不走解释器）

```
python -m PyInstaller packaging\backend.spec
python tools\verify.py pack          # 验产物真的能用（21 项）
```

### ② 打 Tauri 外壳（开发自查）

```
cd tauri\src-tauri
cargo build --release               # 产出 target\release\mpv-config-builder.exe
cd ..\..
python tools\verify.py tauri        # 静态 18 项；实机那半要有 release exe 才跑
```

### ③ 出安装包（一条命令）

```
powershell -File scripts\build_installer.ps1
```

它做三件事，顺序不能反：

1. `python tools\build.py backend` → `dist\MPVConfigBuilderBackend\`（PyInstaller onedir，24 MB）；
2. 把整个目录拷进 `tauri\src-tauri\backend\`（已 gitignore，只是给打包用的暂存）；
3. `cargo tauri build` → `tauri\src-tauri\target\release\bundle\nsis\MPV Config Builder_0.1.0_x64-setup.exe`。

装出来的样子（实测）：`%LOCALAPPDATA%\MPV Config Builder\`，里面有
`mpv-config-builder.exe`、`uninstall.exe`、`backend\MPVConfigBuilderBackend.exe` + `backend\_internal\`。
外壳从资源目录 `backend\` 直接 spawn 后端，不再依赖系统 Python。

**只用 NSIS，不用 MSI**：WiX 的 `light.exe` 默认代码页 1252，遇到产物里的中文文件名
（`docs\` 与数据文件名）直接 `LGHT0311` 失败。NSIS 走 Unicode，已实测能出包、能装、能跑。

**构建机 Python**：PyInstaller 还不支持 3.14+，请用 3.12 / 3.13。
`MPVCB_BUILD_PYTHON` 可以指定解释器（默认 `python`）。

**安装器本身没有自动验证**：`verify.py pack` 验的是后端产物；安装器只做到「本机手动装一遍、
启动、单实例、页面加载」这一层（2026-11-17 实测通过）。以后改 NSIS 配置就要重跑这三步。

### 打包命令要带全（否则文档页与选项库会空）

```
--add-data "data;data"  --add-data "webui\static;webui\static"
--add-data "LICENSE;."  --add-data "docs\user;docs\user"
--add-data "docs\compliance;docs\compliance"   ← 合规要求（NOTICE + 中英产品文档）
```

`packaging/backend.spec` 已按 `docs/user/{zh-CN,en}/` 与 `docs/compliance/` 逐项带上；
不要把整个 `docs/`（含 archive、engineering、adr）塞进发行包。

## 已知限制

- **安装包能出，但没签名**：NSIS 安装器已由 `scripts\build_installer.ps1` 生成并实机
  装过一遍；Windows 仍会拦一次 SmartScreen（「更多信息 → 仍要运行」）。
  按裁定，**不写未签名交代**（README 警告 / 截图 / SHA256 / 杀软提醒一律不做）。
- 只支持 Windows（Tauri 用系统 WebView2；macOS/Linux 分支从未编译过）。
- 仓库里不含 `node_modules` / `target/` / 任何 release 产物（都是产物，随时重生成）。

## 目录结构明细

```
core\                     核心逻辑，与界面无关（31 个模块）
    schema.py             参数表 / shader·vpy 清单 / 原生选项 / 路径辅助
    writer.py             写回（include / merge，原编码、原子写）
    loader.py             读取解析（[profile] 小节单独列出，不混进全局值）
    analyze.py / report.py / score.py / diff.py   体检与报告
    conflicts.py          17 条冲突规则（每条注明依据来源）
    keys.py               按键绑定读写
    vpy.py                多脚本融合
    installer.py / dlcenter.py   mpv-lazy 一键装 / 下载中心
    hardware.py           分辨率 / 刷新率 / GPU 探测
    i18n.py               后端文案双语上下文（T14）
    update.py             版本检测
data\
    mpv_options_zh.json   829 条原始选项 + 727 条中文说明（mpv_doc-CN，GPL-3.0）+ 802 条英文说明（mpv 官方手册）
                          其中 16 条是命令行专用（mpv 标注 not in config files），
                          读取时会滤掉，所以界面里是 813 项
    mpv_keybindings.json  209 条内置默认按键（从你自己的 mpv 里导出）
    mpv_commands.json     86 条 mpv 命令（--input-cmdlist）
    _mpv_options_raw.txt  mpv --list-options 的原始输出（重新生成选项库的输入）
docs\                     文档树：user/{zh-CN,en}/（界面能读的 4 份）+ compliance/ + engineering/ + adr/ + _archive/
scripts\                  启动.ps1（源码运行入口）
tools\
    build.py              构建/生成总入口（options-db / keybindings / icon / ps1 / version / golden）
    verify.py             验证总入口（子命令见上）
    translate_docs.py     中英文档翻译/校验
    gen_compliance.py     生成 docs/compliance/SHA256SUMS
    uidriver.py           浏览器 / CDP 公共驱动（实机验证脚本共用）
    _dump_bindings.lua    mpv 导出按键的临时脚本（build.py keybindings 用）
packaging\
    backend.spec          PyInstaller 配方：把后端打成独立 exe
tauri\                    桌面外壳（唯一外壳，2026-11-16 起；Tauri 3.0.0-alpha.6）
    package.json          Tauri CLI 的 dev/build 入口（可选，直接 cargo build 也能跑）
    src-tauri\Cargo.toml / build.rs / tauri.conf.json
    src-tauri\capabilities\default.json   只开 core:default，窗口名 main
    src-tauri\icons\      icon.ico / icon.png（build.py icon 生成到这里）
    src-tauri\src\main.rs spawn 后端 --stdio、按 id 配对、注入 __MPVCB_INVOKE__、优雅退出
tests\                    单元测试（1038 项，含接口端到端与真实脚本测试；实测见 verify.py docs）
```

## Tauri 桌面外壳（2026-11-16 起是**唯一**外壳）

Electron 已在 2026-11-16 整体移除（`electron/` 目录、`electron-builder` 打包链路、
`verify.py electron|packaged`、`test_electron_exit.py` 全部删除）。现在窗口形态只剩
Tauri 这一套，用的是 **`3.0.0-alpha.6`**（不是 2.x 稳定线）。

判据仍是四条：窗口起、10 个页面能跑、通信通、退出不留孤儿。

```
cd tauri\src-tauri
cargo build                      # 首次约 1m20s，之后增量 30–40s
.\target\debug\mpv-config-builder.exe
```

- **前端只有一份**：`tauri.conf.json` 的 `frontendDist` 直指 `../../webui/static`，
  不在 `tauri/` 下复制副本（副本会漂移，已移除的 `electron/renderer/` 已踩过）。
- **后端走 stdio，不开端口**：`python webui\server.py --stdio`，可用 `MPVCB_PYTHON` /
  `MPVCB_ROOT` 覆盖。页面侧 `api.js` 只看 `__MPVCB_INVOKE__` 在不在，所以当时 9 个页面一行没改（现为 10 个页面）。
- **退出先礼后兵**：关 stdin → 等 1.5s → 不退才 kill（立刻 kill 会打断正在写的 `mpv.conf`）。
- **Tauri 3 的两个坑**（已写进 `Cargo.toml` / `main.rs` 注释）：
  ① 运行时拆包了，`Builder::default()` 不再自带 —— 必须加 `tauri-runtime-wry` 依赖并
  `.runtime(tauri_runtime_wry::Wry::default())`，否则启动即 panic（`RuntimeNotConfigured`）；
  ② `tauri-build` 没有 alpha.6，钉在 `3.0.0-alpha.4`（最新）。
  另外国内 `static.crates.io` 现在 SSL 握手失败，紧急时可放 `src-tauri/.cargo/config.toml`
  指 rsproxy（该目录已 gitignore）。
- **已做**（2026-11-17）：`bundle.active=true` + 后端资源目录 + NSIS 安装包；无边框自绘标题栏
  （顶栏加 `data-tauri-drag-region`，右侧注入 ☰ / — / □ / ✕，走 `mpvcb_window` 命令）；
  原生菜单（标题栏 ☰ 调 `mpvcb_menu`，`MenuBuilder` 弹原生 popup：刷新 / 快捷键帮助 / 退出）；
  单实例锁（`%LOCALAPPDATA%\MPVConfigBuilder\instance.lock` 的 `try_lock`，第二个进程直接退出）。
- **验证**：`py tools\verify.py tauri`（静态 18 项；实机部分需要 exe）。需要 exe 才跑实机；
  进 `verify.py --offline` 全量时没有 exe 就跳过，不算失败。**不进 `precommit`**（首次编译太重）。

## 文档地图

- `README.md`（英文默认）/ `docs/user/zh-CN/README.md`（中文）—— GitHub 首页简介
- `docs/engineering/constraints.md` + `docs/engineering/pitfalls.md` —— 结构约束 + 实测判据，想知道「为什么这么做」看这两份
- 界面里能直接读的四份（guide.html 在线渲染，只有一个来源）：
  `docs/user/zh-CN/getting-started.md` / `docs/user/zh-CN/shader-guide.md` /
  `docs/user/zh-CN/acknowledgments.md` / `docs/user/zh-CN/roadmap.md`

## 致谢（完整版见 `docs/user/zh-CN/acknowledgments.md`）

- mpv / mpv-player 团队 —— 播放器本体与官方手册
- hooke007 —— mpv-lazy / mpv_PlayKit（本工具最重要的参考来源）
- bloc97 (Anime4K)、igv (FSRCNNX / KrigBilateral / SSim)、bjin (mpv-prescalers / RAVU)、
  Artoriuz (ArtCNN)、the-database (AnimeJaNai)、iwalton3 (default-shader-pack)
- VapourSynth 团队、dubhater (mvtools)、AmusementClub (vs-rife)、SVP Team、k7 (K7sfunc)

## 许可与免责

本项目按 **GNU GPL-3.0** 分发 —— 全文见 `LICENSE`。为什么是 GPL-3.0：随包分发的
中文选项说明来自 [mpv_doc-CN](https://github.com/hooke007/mpv_doc-CN)（GPL-3.0），而 GPL-3.0 具传染性。
第三方内容的来源与许可汇总在 `docs/compliance/NOTICE.txt`（分发安装包时要一并带上）。

- 非官方第三方工具，与上述项目及其作者无隶属关系
- 不包含、不重新分发任何第三方二进制或着色器文件；下载功能只指向各项目的官方发布地址
- 第三方资源的版权与许可归原作者所有
- 本工具按现状提供，不附带任何担保；写配置前会自动备份，但仍请自行保留重要副本

评分是启发式指标，不代表实际 FPS 或 Render Time；最终应以 MPV stats、
GPU Render Time、dropped frames 实测为准。
