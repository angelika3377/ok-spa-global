# 开发与发布

本页面向希望运行源码、修改任务、调整模板或发布版本的贡献者。只想使用 ok-spa 请从[快速开始](getting-started.md)开始。

项目使用 Python 3.12、ok-script 3（`ok-script==3.0.31`）和 PySide6 桌面界面，以 AGPL-3.0-or-later 许可开源。

## 项目结构

| 路径 | 内容 |
| --- | --- |
| `src/config.py` | 应用默认设置、任务注册和触发分支 |
| `src/tasks/` | 一次性任务与常驻触发任务 |
| `src/` | 视觉识别、输入、地产流程、模板分组、更新和诊断等模块 |
| `src/run_coordinator.py` | 运行、焦点暂停与显式停止的协调入口 |
| `src/foreground_session.py` | 咖啡工坊、红藤卡牌共用的前台会话生命周期 |
| `src/frame_geometry.py` | 截图画面的客户区裁切、16:9 校验与参考分辨率换算 |
| `src/compat/ok_script/` | ok-script / pyappify 兼容适配器的统一安装入口 |
| `assets/` | 战斗、咖啡工坊、红藤卡牌、活动导航和通用模板资源 |
| `tests/` | 离线单元测试、任务测试及 `images/`、`fixtures/` 样本 |
| `tools/` | 检查脚本和 MCP 调试客户端 |
| `i18n/` | `zh_CN` 与 `en_US` 的 gettext 文案 |
| `docs/` | 中英文文档源文件，由 MkDocs 构建 |
| `.github/workflows/` | 测试、打包、发布和可选上传流程 |

## 架构边界

- 运行协调：`RunCoordinator` 统一持有项目发起的焦点暂停与显式停止决策，`FocusPauseController` 只保留 Qt 定时器适配，停止热键和启动控制器通过同一协调器协作。ok-script 执行器仍是实际暂停、恢复动作的执行者；手动暂停、MCP 独占等外部状态保持权威，焦点恢复不会覆盖它们。
- 前台会话：咖啡工坊和红藤卡牌的会话共用 `ForegroundSession` 的停止/暂停/焦点检查、抓帧、输入、计时和截图生命周期；玩法适配器只提供退出异常、帧归一化和各自的输入细节。截图画面的客户区裁切、16:9 校验和参考分辨率缩放集中在 `src/frame_geometry.py`。
- 框架兼容：所有 ok-script / pyappify 私有接口适配由 `src/compat/ok_script/__init__.py` 的 `install()` 统一安装。`main.py` 使用 `full` 模式，`main_debug.py` 和 `web_main.py` 使用 `minimal` 模式；升级 ok-script 前先检查该入口和 `tests/TestCompatibilityFacade.py`。
- 子会话解释器：源码版经 `tools/run_ok_spa.pyw` 用基础 Python 启动时，`sys.executable` 本身不带项目依赖。`src/child_session_python.py` 让 ok-script 改用项目 `.venv` 的 `pythonw.exe` 拉起子会话代理（自动启动、SYSTEM 计划任务与 UAC 助手都走这一处），子会话里的游戏启动助手也复用同一解析；真实虚拟环境与打包版沿用 ok-script 原有选择。
- 界面补丁自检：任务/设置界面、模板分组工具栏、更新来源按钮和 GitHub 更新地址由 `src/ui_polish.py`、`src/template_groups_ui.py`、`src/update_source_ui.py`、`src/update_mirror.py` 在运行时 monkeypatch。每个安装入口都会先经过 `src/ui_patch_guard.py`：只有已安装的 ok-script 版本等于 `SUPPORTED_OK_SCRIPT_VERSION`，且该功能依赖的上游类、方法和常量全部存在时才替换；版本不符或接口缺失会记录日志并跳过整组补丁，界面回退到 ok-script 原版，不会留下半套补丁。升级 ok-script 时先更新 `requirements.txt` / `pyproject.toml` 的固定版本，再核对 `ui_patch_guard.py` 中的版本与契约，并运行 `tests/TestUiPatchGuard.py`。
- 流程拆分：`TrainingFlow` 对外的流程方法保持不变，内部将历练导航和战斗循环拆成可单独测试的步骤，回归用例覆盖原有分支和输入释放顺序。
- 红藤卡牌：`CardGameRunner` 保留会话、OCR 与战役流程，并把状态持久化、商店交易、回合出牌分别委托给 `src/cardgame/store.py`、`shop.py`、`pilot.py`；原有 runner 方法名继续作为兼容入口，便于测试和渐进迁移。
- 日常任务：`src/daily_plan.py` 统一保存步骤/执行组元数据及中英文标题、说明，`src/training_options.py` 统一保存历练默认值、选项和范围；面板只负责渲染。自定义内联双语文案的语言选择集中在 `src/ui_text.py`。日常页每秒的定时刷新和任务事件刷新只写入实际变化的控件状态；历练设置重载时，只有分类对应的副本列表变化才清空并重建下拉框，避免空闲刷新导致闪烁或打断正在操作的下拉菜单。
- 诊断日志：`src/diagnostic_log.py` 复用单个轮转文件 handler，并在目标变更、重置和进程退出时关闭；写入失败仍不影响任务执行。

## 本地运行

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt --no-deps
.\.venv\Scripts\python.exe main_debug.py
```

`.venv/`、`logs/`、`configs/`、`screenshots/`、`cache/`、`site/` 和构建产物是本机运行产物，不应提交到版本库。

## 任务与设置

- 手动执行的一次性任务继承 `BaseTask`，按玩法放在 `src/tasks/`，并注册到 `src/config.py` 的 `onetime_tasks`。周期检查的常驻任务继承 `TriggerTask`，注册到 `trigger_tasks`；辅助战斗使用独立的 `trigger_branch`。
- 任务设置的默认值写在任务类的 `default_config` 中，配置项说明写在 `config_description` 中。任务名称、提示和选项文案通过 gettext 提供。
- 新增任务、修改任务注册或配置结构后，需要重启应用才能在界面中看到。只修改任务 Python 逻辑时，可以在开发过程中重新加载对应模块。
- 用户文档只描述可观察的行为和用户可调整的设置。模板名称、特征点坐标、测试辅助函数名和某次排查的具体过程应留在源码注释或开发记录中；如果技术细节会影响使用，请改写成用户能观察到的现象和操作方法。

## 模板与画面资源 {#templates-and-visual-assets}

`assets/battle/` 保存简化战斗、化解和闪避相关模板，`assets/coffee/`、`assets/cardgame/` 保存对应玩法资源，`assets/navigation/templates/` 保存咖啡工坊与红藤卡牌的 1920×1080 活动导航裁图，`assets/templates/` 保存登录、跳过剧情和线索等通用模板。

- 开发、截图、标定和测试以真实 **16:9** 画面为主，首选 2304×1296 采集，同时兼容 1920×1080 等常见分辨率和最低 1280×720 的客户端区域。不要把 16:10 截图拉伸后当作 16:9 样本。
- 16:10 模板仅作历史兼容。旧的 16:10 模板在重新拍摄并标定前，按尚未适配 16:9 处理。
- 模板页的分组用于整理同一界面的不同外观样本或不同用途的截图，例如同一线索图标的多个变体。分组保存在 `ok_templates/template_groups.json`，不会修改原始模板图片或 COCO 标注，也不代表任意新截图都能被识别。`TemplateGroupBook` 维护按不区分大小写的文件名建立的反向索引，查询图片所属分组为常数时间；增删、改名、移动和清理时同步维护该索引。
- 修改识别规则后，应分别验证正面样本、外观变体、遮挡、失焦和不匹配画面，确认不会在普通界面上误触发。
- 固定截图模板统一走 `src/template_vision.py`：先按原模板、原阈值做普通彩色匹配，命中即原样返回；仅有未命中时才用灰度高通轮廓响应参与兜底，并只在 0.9～1.1 的轻微缩放范围内搜索。特征模板查询由 `RobustFeatureMixin` 接入，自定义预处理、掩码、内联模板和非默认匹配方法仍走 ok-script 原流程。咖啡工坊的定位复用上述灰度兜底。卡牌点数先按原二值字形做原始模板相关匹配，低分时沿用原有的二值差分稳健评分；仍低于接受阈值时，才对原始灰度字形做一次有限的亮度和轻微缩放兜底，只有高分且明显领先第二候选才采信。该兜底不修改模板，也不放宽最终置信度，偏暗、发灰或低对比的手牌仍须通过原有的 `rank_conf` / `suit_conf` 校验。卡牌花色先按原高饱和颜色投票识别；低饱和图案未达阈值时，才在固定花色区域内检查颜色差掩码的领先幅度及放宽色相后的占比，证据不足仍返回不确定。`src/battle_vision.py` 已有自己的稳健匹配，不改用此流程。新增模板或识别入口时应复用这些适配器，并补充原路径命中、缩放/亮度退化命中与负例测试。

### Windows 抓屏兼容性 {#screen-capture-compatibility}

ok-spa 启动时会于 ok-script 初始化前检查抓屏能力。在 Windows 10 2004（build 19041）及更新系统上，如果系统提供 ok-script 需要的 WinRT `GraphicsCaptureItem` 接口，会允许 ok-script 将 WGC（Windows Graphics Capture）视为可用；更旧的系统或接口不可用、激活失败时，沿用 ok-script 原有的可用性判断与抓屏回退，不会修改已安装的 ok-script 文件。实际选中 WGC、BitBlt 还是其他后端仍由 ok-script 决定，能否稳定抓帧也取决于显卡驱动、游戏窗口模式和运行会话；如遇问题时请记录 Windows 版本、窗口模式与日志中的抓屏后端信息。

**黑帧回退** 在 `src/capture_fallback.py`：ok-script 3.0.31 的 `ok/device/capture_methods/update.py` 只在某个后端拿不到第一帧（`WGC_FIRST_FRAME_TIMEOUT`）时换下一个，返回黑帧算成功，因此「能抓帧但整屏黑」不会自动换后端（上游 issue #46：Win11 2560×1440 下待办事项界面 WGC 全黑）。该适配器包装 `ok.device.capture_methods.base.BaseCaptureMethod.get_frame`（幂等 marker，由 `_install_foundations()` 在 `OK(config)` 之前安装；设备管理器晚于安装器创建，所以 `get_frame` 首次调用时才解析 `og.device_manager`，解析失败不缓存结果，下一帧重试），逐帧用 `blank_frame()` 判断近黑（`max<=24` 且 `mean<6`，四通道帧先丢掉 alpha，避免 BGRA 全黑帧的 alpha=255 把画面判成亮），同一后端连续 `BLANK_RUN=3` 帧近黑且持续至少 `BLANK_MIN_SECONDS=1` 秒才动作（时间下限避免轮询快于抓屏刷新时把同一帧缓存黑画面重复计数，也为淡入淡出留出缓冲）：按 `DeviceManager.windows_capture_config['capture_method']` 的顺序取下一个未尝试后端（读不到时退回 `available_capture_methods({'device': 'windows'})`；字符串单值、类对象与列表都接受），经公共 `DeviceManager.set_capture()` 切换（与子会话切换同一入口；调用前释放内部锁，由 `_switching` 门挡住并发观察者，避免异步重启抓屏线程时与 `observe()` 互相等待），最多 `MAX_SWITCHES=2` 次，之后写错误日志不再尝试；切换是否生效以回读 `config['capture']` 为准，被拒、异常或已耗尽都记为 exhausted 并停手，永不抛出，抓屏本身不受影响。后端身份要把 `get_name()` 的显示名（`Windows Graphics Capture`、`BitBlt_True`、`ForegroundBitBlt`、`Direct3D Desktop Duplication` 等）映射回配置里的 id（`WGC`、`BitBlt_RenderFull`、`BitBlt`、`DXGI` 等，见 `CAPTURE_IDENTITIES`），否则永远匹配不上配置列表；`set_capture` 异步重启，旧后端还会再喂几帧，适配器只认新后端身份的帧（`awaiting` 门），避免刚切过去就被旧帧计数而提前耗尽。子会话（`device_manager.in_child_session`）与不在配置列表里的后端（如 ChildSession）不参与切换；`observe()` 只看帧，`reset()` 供测试或新运行清零。刻意用「连续多帧」而不是单帧，避免剧情淡入淡出/加载过场误切换。切换与手动在连接设置里改抓屏方式等价，会把选择持久化到设备配置（`configs/devices.json`），不会事后恢复原值。实现细节见模块 docstring，测试见 `tests/TestCaptureFallback.py`（黑帧判定、合法灰帧、连续帧阈值、逐级切换、上限、拒绝/异常不抛、子会话跳过、安装幂等、解析器重试、管理器重建重绑、旧后端帧忽略、显示名映射、配置读取回退、黑帧持续时间窗、切换时不持锁、以及钉住 ok-script 3.0.31 源码契约的 `TestOkScriptCaptureContract`）。移除条件：ok-script 自己把持续黑帧视为后端失效并回退时删除该适配器。

## 检查与测试

```powershell
.\.venv\Scripts\python.exe run_tests.py
.\.venv\Scripts\python.exe .agents\skills\ok-script-i18n\scripts\task_i18n_helper.py check --i18n i18n
.\.venv\Scripts\python.exe -m mkdocs build --strict
```

`tools/check.py` 会一起执行上述检查。测试必须可以离线运行：

- 使用 `TaskTestCase` 和 `tests/images/` 中的真实截图，用 mock 或假实现替代输入、帧源、OCR 和等待。
- 不要在单元测试中向真实游戏发送键鼠输入，也不要依赖正在运行的游戏。
- 涉及领取、资源消耗和恢复的逻辑，至少覆盖成功、超时、读数不一致、任务暂停或窗口无效、重复运行，以及默认后台交互不要求前台但仍尊重实际前台用户操作等情况。
- 视觉和输入判断应验证画面条件、冷却、释放按键和恢复执行，不要把帧率或固定耗时写进测试假设。
- 领取类任务共用的输入安全机制是 `src/input_guard.py`：每次输入前以只读方式检查任务是否已停止、游戏窗口是否有效、执行器是否暂停；当游戏实际位于前台时，还会检查用户是否正按着修饰键或鼠标键。任何一项无法确认都拒绝发送输入。领取结果由各任务按画面回执确认，未确认时只停止当前步骤，不写入跨运行的记录，也不会自动重试或阻止下一次运行；新增领取入口应复用输入安全检查，而不是各自实现重试。
- `tests/TestSyntheticWindow.py` 在离屏 Qt 画布上用代码绘制合成界面，再交给真实识别器读取，用于验证「界面渲染 → 抓图 → 识别」链路而不依赖游戏窗口；合成样本只补充真实截图，不能替代真机验证。`tests/TestInputGuard.py` 覆盖用户按键占用、失焦与任务已停止等拒绝路径。
- 截图隐私逻辑在 `src/screenshot_privacy.py`：默认开启的 `Mask Private Info in Screenshots` 开关只控制一个固定区域——按 1920×1080 实机截图标定的左下角 UID 框，用黑色纯色填充，不再提供其他区域选项。它包装 `Screenshot.to_pil_image` 与 `NotificationManager._send` 并实时读取全局设置，不修改识别用的原始帧，也不处理模板采集；模板采集需要原始像素，遮挡会破坏模板资产，所以只能在设置说明中提醒用户不要分享未打码模板。不要把遮罩放到识别链路的帧源里，也不要把日志或报告称为已脱敏。`tools/diagnose_screenshot.py` 的独立遮罩参数也是另一条路径，预设只保留 `uid`，自定义相对坐标矩形仅供离线诊断使用。`tests/TestScreenshotPrivacy.py` 覆盖 UID 位置与纯黑填充、旧区域配置被忽略、显式关闭、原图不变和通知遮挡；`tests/TestWgcCompat.py` 覆盖构建号门槛、接口探测与安装。模板/截图相关测试不依赖真实游戏窗口。
- 错误截图与日志导出由 `src/error_screenshots.py` 和 `src/log_export.py` 接管 ok-script 的扩展点：`TaskExecutor.error_screenshot_name` 只记录任务类名与异常类名，`Screenshot.add_task` 对 `screenshots/error/` 改为在回调内同步调用 `generate_screen_shot`（保留隐私遮挡与标注框），并把相对路径写入 `ok-script.log`、诊断日志和事件日志；`Screenshot._cleanup_folders` 在老化或清空其他截图时保留 `error/`，只把它裁剪到最新 40 张。`install_log_export()` 替换 `ok.util.log_export.build_log_archive`：错误截图最先写入且不受 24 小时限制（最多 8 张、不超过 20 MB 预算的一半，最新一张始终保留），`logs/` 下的 PNG 等二进制文件不再按文本日志处理而只在剩余空间里加入，随后是文本日志与其他近期截图。`logs/` 只把 `.log/.txt/.jsonl/.json/.csv/.err/.out`（含轮转副本）当作文本日志，其余脚本、笔记、归档与开发草稿直接忽略；缓存/依赖目录、嵌套的 `logs`/`screenshots` 以及根目录带 `export_info.txt` 的已解压旧导出会被跳过；`logs/` 下只额外收录 PNG 等图片截图，zip/7z/mp4 不再加入。`tests/TestErrorScreenshots.py` 与 `tests/TestLogExport.py` 离线覆盖这些规则；不要改回依赖异步队列保存错误截图，也不要让普通截图清理清空 `error/`，更不要把 `logs/` 下的开发脚本打进导出包。
- 基础可靠性由三个独立小模块组成，由 `src/compat/ok_script` 的 `_install_foundations()` 在所有入口构造 `Config` 之前安装（`main_debug.py`、`web_main.py` 的兼容入口也会先调用一次 `install_ok_compat()`）：`src/config_guard.py` 接管 `ok.util.file.read_json_file`/`write_json_file` 并同步重定向已加载 `ok.*` 模块里的别名，写入走同目录临时文件 + `os.replace`，解析失败先备份为 `.corrupt-<时间>.json` 再返回 `None`；`src/capture_health.py` 只在 `BaseCaptureMethod.get_frame` 外层做被动计数（按后端、耗时、空帧、异常、后端切换、相邻成功帧指纹），不重试、不改超时、不丢帧；`src/diagnostics_export.py` 生成环境、采集健康与脱敏配置三份 JSON，由 `src/log_export.py` 在写 `export_info.txt` 之前加入压缩包并从预算中预留。`src/task_diagnostics.py` 的 `run_error` 额外记录 `failure_site`（跳过自身包装帧后的最内层项目帧）。`tests/TestConfigGuard.py`、`tests/TestCaptureHealth.py`、`tests/TestDiagnosticsExport.py` 离线覆盖；以后扩展采集或导出能力时沿用这种“只观察不改变执行行为、导出内容先算预算、脱敏不保证完整”的边界，不要引入后台输入或自动重试任务。

### 离线截图诊断 {#offline-screenshot-diagnosis}

需要确认某张截图为什么被识别为不可用、或想在不启动游戏的情况下检查界面状态时，可以使用离线诊断工具：

```powershell
.\.venv\Scripts\python.exe tools\diagnose_screenshot.py screenshot.png
.\.venv\Scripts\python.exe tools\diagnose_screenshot.py shot.png --mask uid --mask 0.0,0.0,0.2,0.1 --out reports/screenshot-diagnosis
```

工具只读取本地图片，不抓屏、不发送输入、不运行 OCR，也不修改原图。它在输出目录（默认 `reports/screenshot-diagnosis/<文件名>/`，已被 git 忽略）生成遮挡后的预览图和 JSON 报告；退出码 `0` 表示画面可用，`2` 表示不可用或输入无法读取，报告仍会写出。默认将 `uid` 区域涂黑，预设只有 `uid`；离线诊断可重复使用 `--mask` 追加相对坐标矩形，只有确认图片不含隐私信息时才使用 `--no-mask`。不要把包含 UID、聊天或昵称的原始截图直接贴到公开 Issue。

## 使用 MCP 调试

源码运行默认启用内置 MCP 服务，发布包默认关闭。它只监听 `127.0.0.1`，每次启动的端口和一次性 bearer token 会写入 `logs/mcp/connections/<pid>-<port>.json`，端口可在主配置中修改。MCP 能读取画面、执行代码和发送输入，请勿把 token 或连接文件交给不可信的人。

仓库提供了封装客户端：

```powershell
.\.venv\Scripts\python.exe tools\mcp_call.py servers
.\.venv\Scripts\python.exe tools\mcp_call.py tools
.\.venv\Scripts\python.exe tools\mcp_call.py tasks
.\.venv\Scripts\python.exe tools\mcp_call.py call screenshot
'{"source": "(self.width, self.height)"}' | .\.venv\Scripts\python.exe tools\mcp_call.py call run_code -
'{"task_ids": ["src.tasks.AutoEstateTask.AutoEstateTask"]}' | .\.venv\Scripts\python.exe tools\mcp_call.py call reload_tasks -
.\.venv\Scripts\python.exe tools\mcp_call.py wait <run_id>
```

使用要点：

- Windows PowerShell 5.1 可能吞掉内联 JSON 的双引号。带参数的工具调用请从标准输入传入 JSON，或写入 UTF-8 文件后使用 `@args.json`；`screenshot` 等无参数调用可以省略参数。
- `run_code` 的 `source` 是模块级代码，不能在顶层写 `return`，最后一个表达式就是返回值。`self` 是新的任务实例，修改 `self.config` 只影响本次调用；`ocr()` 等异步方法需要 `await`。
- `reload_tasks` 接收 `tasks` 输出的完整 ID（`模块.类`），不是短类名。新增任务注册或配置结构变化仍需重启应用。
- 有一次性或触发任务已启用、排队或正在运行时，新的 MCP `run_task`、`run_code` 或 `reload_tasks` 会返回执行器忙碌，不会停止任务、暂停触发任务或切换游戏窗口；请先在界面里关闭对应的自动任务开关。自动任务全部关闭后 MCP 才能执行代码，且准备和运行 MCP 探测时不会启动、恢复或拉前游戏窗口。一次只能运行一个 run。`stop_task` 结束当前 MCP 运行；`exit_process` 会退出整个应用并关闭界面，请谨慎使用。
- 查看原始画面使用 `screenshot`，查看完整日志请读取 `get_run_status` 返回的 `log_path` 指向的 `run.log`。MCP 运行期间不要用桌面自动化同时操作同一个窗口。
- 真机 WGC 抓屏和默认的 Pynput/PyDirect 前台输入需要在普通用户的交互桌面会话中运行，运行时游戏需处于前台。实验性的 `PostMessage` 输入也有同样要求，且不能用于历练分类页签或自动战斗。ChildSession 子会话方式需要先在 Windows 中启用子会话并以 Windows 账号登录，由子会话代理截屏和发送键鼠；没有可用的子会话或游戏时只能用离线替身后端测试，不能当作真机验证。受限沙箱、低权限子进程或无桌面的 CI 不能用于真机键鼠验证。
- 调试和验证优先使用内置 MCP，不要另外编写直接启动 `init_ok` 的探测脚本。

## 多语言与文档

修改任务名称、设置说明或用户可见文案时，同步更新 `i18n/zh_CN/LC_MESSAGES/ok.po` 和 `i18n/en_US/LC_MESSAGES/ok.po`，再重新生成对应的 `ok.mo`。可以使用以下命令检查遗漏：

```powershell
.\.venv\Scripts\python.exe .agents\skills\ok-script-i18n\scripts\task_i18n_helper.py check --i18n i18n
```

任务类、日志和保存的报告以英文作为稳定的规范文本；配置键、选项值和内部状态也不要为了界面显示而改写。简体中文界面由 `src/task_ui_i18n.py` 在显示层翻译：启动入口安装只处理任务 `app` 上下文的 Qt 翻译器，任务通过 `LocalizedTaskMixin` 仅在界面边界翻译校验结果，目录未收录的动态通知由该模块的规则处理。英文界面保持原文。新增任务须继续继承带该混入的基类；新增可见文案时同时更新两份 gettext 目录，并为需要拼接数值或异常类型的动态通知补充 `tests/TestTaskUiI18n.py` 中的用例。

文档变更需要同步更新 `README.md`、`README_en.md`、`docs/*.md` 和 `docs/en/*.md`；调整导航时检查 `docs/mkdocs.yml`。写完后运行严格构建，确保没有失效链接、缺失锚点或只更新一种语言：

```powershell
.\.venv\Scripts\python.exe -m mkdocs build --strict
```

## 打包、更新与发布

- `pyappify.yml` 定义 Windows 独立包、随包 Python、图标以及 GitHub Releases 与 Mirror 酱更新源。`pyappify` 是运行时组件，本地没有独立打包 CLI，不支持 `python -m pyappify`。
- 发布版版本号在运行时解析：`use_git_url: true` 会克隆标签对应的仓库，工作流对工作区 `src/config.py` 的改写不会进入安装包。`src/config.py` 保留 `version = "dev"` 作为源码标记；打包运行时通过 `pyappify.is_package_install()`（HTTP/ZIP 包）或 `pyappify.updates.uses_launcher()`（Git setup 启动器）识别发布版，并读取 `pyappify.app_version` 作为版本号。发布版因此不会启用仅限源码的开发 MCP，也不会套用源码任务栏身份；源码运行仍保持 `dev`。
- 自更新安装包必须使用 Git 源构建：`pyappify.yml` 的每个 profile 都要配置与 `update.sources` 一致的公开 HTTPS `git_url`（本仓库为 `https://github.com/yiboTvT/ok-spa.git`），`.github/workflows/build.yml` 的打包步骤要保持 `use_git_url: true`。不要省略 `git_url` 或设置 `use_git_url: false`：Action 会改为打包本地单提交快照，删除快照仓库的 `origin` 并清空 `app.json` 的 `git_url`，生成的安装程序只能看到打包时的版本，启动器和软件内更新都会失效。`package_update: true` 为全量压缩包和新的 HTTP setup 提供基于 `pyappify-package.json` 的包更新路径，但不能修复从旧 setup 安装的离线 Git 快照。已发布的旧安装器不会自动获得构建配置修复，需手动安装一次修复后的安装包。
- 版本号约定：正式版标签用 `vX.Y`（也兼容三段 `vX.Y.Z`），例如 `v0.15`；正式版之后的测试版不换基础版本号，直接追加 `betaN`，例如 `v0.15beta1`、`v0.15beta2`，序号只增不重置。下一次正式版按最后一段递增（`v0.15` → `v0.16`）。工作流会把 `betaN` 标签自动标记为 GitHub Pre-release，默认自动更新只接收正式版；客户端启动时会修正 PyAppify 对测试版的比较与排序，使勾选测试版后能把它识别为基于同号正式版的更新。旧式 `v0.1.4-beta.1` 只作历史记录保留。
- 推送 `v*` 标签后，`.github/workflows/build.yml` 会运行测试，并固定使用 `ok-oldking/pyappify-action@b5cdc88a19d855e43e60810f1d93e1638f991323`（`version: v2.0.1`）打包。打包步骤设置 `build_setup: true`、`package_update: true`、`use_git_url: true`，生成原版 Git setup、带 `-http-update` 的 HTTP setup、全量 ZIP 和更新元数据。HTTP setup 将依赖与更新元数据记录在 `pyappify-package.json` 中，通过 HTTP 获取依赖和更新，不要求本机安装 Git/pip；两种 setup 使用不同的入口和卸载项，必须安装到独立目录。源码运行不会自动更新。
- 打包后、生成增量补丁前，工作流运行 `python test_http_setup.py pyappify_dist`。脚本确认原版 Git setup 含 Git 仓库与 pip，并检查 HTTP setup 不含 Git 仓库、入口文件与更新源完整、包清单与全量 ZIP 一致、文件哈希匹配；在管理员权限下还会启动安装后的探测入口，核对版本、profile、包更新模式与更新源。若在非管理员环境运行，脚本仍检查包内容，但跳过实际启动探测。
- 打包完成后，工作流会运行 `tools/build_incremental_updates.py`：读取本次全量包内的文件清单，通过 GitHub API 找到最近 10 个可用的旧版本发布，并用范围请求只读取旧全量包内的清单，为每个旧版本生成 `*-patch-<新版本>-from-<旧版本>.zip`。补丁包只包含新增和修改的文件及 `changes.json`；如果补丁不会比全量包小，则不为该版本写入补丁。生成的补丁和校验信息会写入更新索引的 `deltas`，并随 Release 一起发布。
- 发布步骤之前，工作流会运行 `tools/verify_release.py --dist pyappify_dist --index pyappify_dist/ok-spa-win32-Global-update.json --expect-version "<标签>"` 校验真正要上传的产物：更新索引与嵌入清单的版本一致、全量包和每个补丁的大小与 SHA-256 与索引相符、压缩包可读且清单列出的文件内容一致、没有混入 `configs/`、`logs/`、`reports/`、`screenshots/`、`cache/`、`site/` 等本机产物，并且每个补丁确实比全量包小。校验失败会让工作流在该步骤停止，不会发布。也可以用同一命令在本地检查 `pyappify_dist/` 中的构建结果。
- 现有 PyAppify 更新器会优先选择 `deltas` 中 `from` 与已安装版本清单一致的补丁包，下载后校验 SHA-256 和基础文件，再替换变更文件；校验失败或没有匹配补丁时自动回退到按需读取或全量下载。旧版本没有补丁条目也能正常更新，因此客户端无需另写一套更新器。自定义 GitHub 镜像站同样作用于补丁下载。
- 发布前应确认真实版本变更和可下载的 Release 资产，不要伪造版本号或随意创建标签。
- 从 GitHub 下载较慢时，用户可在**关于 → App update**的**自定义GitHub镜像站(可选)**中配置；检查版本列表仍会访问 `api.github.com`。对应设置保存在 `configs/update_mirror.json`，也可用环境变量 `OK_SPA_UPDATE_MIRROR` 指定。`src/update_mirror.py` 将更新源路由改为自动选择：有 Mirror 酱 CDK 时优先 Mirror 酱，失败后回退 GitHub；没有 CDK 时只走 GitHub，经自定义镜像站（若已配置）或直连。`src/update_source_ui.py` 将 CDK 输入、保存和购买按钮合入应用更新卡片，不再显示独立更新源栏或手动选择器；无 CDK 时不显示 Mirror 酱所需的提示，也不查询或尝试 Mirror 酱。
- 源码运行由 `src/dev_update_source.py` 接入同一套自动更新源检查体验：仅在 `pyappify.is_package_install()` 为假时，把发布包的自动路由、Mirror 酱 CDK 校验／保存和版本列表查询适配到源码模式。CDK 保存在 `configs/dev_update_source.json`，也可用 `PYAPPIFY_MIRRORCHYAN_CDK` 提供；旧的 `PYAPPIFY_UPDATE_SOURCE` 与已保存的手动选择不再生效。Mirror 酱版本查询使用与 `pyappify.yml` 一致的 `rid: yiboTvT_ok-spa` 和 `os: win`，不携带 CDK，不占用每日下载次数；查询失败时与发布包一样回退到 GitHub 列表。该适配只绕过 UI 的源码门禁，不伪装成已安装包，也不替换 `update_to_version`，所以源码升级仍由原有 Git 更新流程执行，不会下载或应用发布包。CDN 的未鉴权发布说明可能只是占位提示；不要提交包含 CDK 的本地配置。
- 发布前需在上游仓库配置 Actions Secret `MirrorChyanUploadToken`。Release 附件上传完成后，构建工作流会触发上传，将推荐给用户的 HTTP setup（`win/x64`）和全量 ZIP（`win`，架构留空）同步到 Mirror 酱的 `yiboTvT_ok-spa`。应用内更新使用 ZIP，补丁和更新索引保留在 GitHub；Release 正文末尾附有带来源标记的 Mirror 酱入口。发布说明由 `MirrorChyan/release-note-action` 从 Release 正文同步；修改 Release 正文触发 `release` 的 `edited` 事件，也可手动触发该工作流，而应用通过未携带 CDK 的版本接口读取说明时可能得到占位内容。
- GitHub 推送受限时，可使用 `gh api` 或等价的认证方式。不要为此改写提交历史或泄露凭据。

## 提交前检查

确认 `git status` 只包含预期的源码、测试、文案和文档修改，不提交运行产物或个人配置。运行 `tools/check.py` 或上面的三项独立检查，并确认中文和英文用户文档内容一致。许可证全文见 [`LICENSE`](https://github.com/yiboTvT/ok-spa/blob/main/LICENSE)，第三方来源和原始许可见 [`third_party/`](https://github.com/yiboTvT/ok-spa/tree/main/third_party)。
