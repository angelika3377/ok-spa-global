# 开发与发布

本页面向希望运行源码、修改任务、调整模板或发布版本的贡献者。只想使用 ok-spa 请从[快速开始](getting-started.md)开始。

项目使用 Python 3.12、ok-script 3（`ok-script==3.0.23`）和 PySide6 桌面界面，以 AGPL-3.0-or-later 许可开源。

## 项目结构

| 路径 | 内容 |
| --- | --- |
| `src/config.py` | 应用默认设置、任务注册和触发分支 |
| `src/tasks/` | 一次性任务与常驻触发任务 |
| `src/` | 视觉识别、输入、地产流程、模板分组、更新和诊断等模块 |
| `assets/` | 战斗、咖啡工坊、红藤卡牌、活动导航和通用模板资源 |
| `tests/` | 离线单元测试、任务测试及 `images/`、`fixtures/` 样本 |
| `tools/` | 检查脚本和 MCP 调试客户端 |
| `i18n/` | `zh_CN` 与 `en_US` 的 gettext 文案 |
| `docs/` | 中英文文档源文件，由 MkDocs 构建 |
| `.github/workflows/` | 测试、打包、发布和可选上传流程 |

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
- 模板页的分组用于整理同一界面的不同外观样本或不同用途的截图，例如同一线索图标的多个变体。分组保存在 `ok_templates/template_groups.json`，不会修改原始模板图片或 COCO 标注，也不代表任意新截图都能被识别。
- 修改识别规则后，应分别验证正面样本、外观变体、遮挡、失焦和不匹配画面，确认不会在普通界面上误触发。
- 固定截图模板统一走 `src/template_vision.py`：先按原模板、原阈值做普通彩色匹配，命中即原样返回；仅有未命中时才用灰度高通轮廓响应参与兜底，并只在 0.9～1.1 的轻微缩放范围内搜索。特征模板查询由 `RobustFeatureMixin` 接入，自定义预处理、掩码、内联模板和非默认匹配方法仍走 ok-script 原流程。咖啡工坊的定位复用上述灰度兜底。卡牌点数先按原二值字形做原始模板相关匹配，低分时沿用原有的二值差分稳健评分；仍低于接受阈值时，才对原始灰度字形做一次有限的亮度和轻微缩放兜底，只有高分且明显领先第二候选才采信。该兜底不修改模板，也不放宽最终置信度，偏暗、发灰或低对比的手牌仍须通过原有的 `rank_conf` / `suit_conf` 校验。`src/battle_vision.py` 已有自己的稳健匹配，不改用此流程。新增模板或识别入口时应复用这些适配器，并补充原路径命中、缩放/亮度退化命中与负例测试。

### Windows 抓屏兼容性 {#screen-capture-compatibility}

ok-spa 启动时会于 ok-script 初始化前检查抓屏能力。在 Windows 10 2004（build 19041）及更新系统上，如果系统提供 ok-script 需要的 WinRT `GraphicsCaptureItem` 接口，会允许 ok-script 将 WGC（Windows Graphics Capture）视为可用；更旧的系统或接口不可用、激活失败时，沿用 ok-script 原有的可用性判断与抓屏回退，不会修改已安装的 ok-script 文件。实际选中 WGC、BitBlt 还是其他后端仍由 ok-script 决定，能否稳定抓帧也取决于显卡驱动、游戏窗口模式和运行会话；如遇问题时请记录 Windows 版本、窗口模式与日志中的抓屏后端信息。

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
- 领取类任务共用的安全机制分为两层：`src/input_guard.py` 在每次输入前以只读方式检查任务是否已停止、游戏窗口是否有效、执行器是否暂停；当游戏实际位于前台时，还会检查用户是否正按着修饰键或鼠标键。任何一项无法确认都拒绝发送输入；`src/action_journal.py` 与 `src/action_gateway.py` 则在点击领取前把意图持久化写入守卫文件，只有画面给出预期回执后才清除，崩溃、超时或读数不确定时会保留记录并阻止下一次领取。城市地产使用 `configs/estate-guard.json`，「日常任务」页的奖励章节使用同目录下的 `configs/daily-guard.json`，自动历练的扣费与结算使用同目录下的 `configs/training-guard.json`。新增领取入口应复用这两层，而不是各自实现重试。
- `tests/TestSyntheticWindow.py` 在离屏 Qt 画布上用代码绘制合成界面，再交给真实识别器读取，用于验证「界面渲染 → 抓图 → 识别」链路而不依赖游戏窗口；合成样本只补充真实截图，不能替代真机验证。`tests/TestInputGuard.py` 与 `tests/TestDailyClaimGuard.py` 覆盖用户按键占用、失焦、守卫文件损坏与重复运行等拒绝路径。
- 截图隐私逻辑在 `src/screenshot_privacy.py`：默认开启的 `Mask Private Info in Screenshots` 与 `Screenshot Privacy Regions` 控制写入磁盘的截图副本和通知外发图片。它包装 `Screenshot.to_pil_image` 与 `NotificationManager._send` 并实时读取全局设置，不修改识别用的原始帧，也不处理模板采集；模板采集需要原始像素，打码会破坏模板资产，所以只能在设置说明中提醒用户不要分享未打码模板。不要把遮罩放到识别链路的帧源里，也不要把日志或报告称为已脱敏。`tools/diagnose_screenshot.py` 的独立遮罩参数也是另一条路径。`tests/TestScreenshotPrivacy.py` 覆盖默认区域、关闭与异常配置回退、原图不变、通知打码；`tests/TestWgcCompat.py` 覆盖构建号门槛、接口探测与安装。模板/截图相关测试不依赖真实游戏窗口。

### 离线截图诊断 {#offline-screenshot-diagnosis}

需要确认某张截图为什么被识别为不可用、或想在不启动游戏的情况下检查界面状态时，可以使用离线诊断工具：

```powershell
.\.venv\Scripts\python.exe tools\diagnose_screenshot.py screenshot.png
.\.venv\Scripts\python.exe tools\diagnose_screenshot.py shot.png --mask uid --mask chat --mask 0.0,0.0,0.2,0.1 --out reports/screenshot-diagnosis
```

工具只读取本地图片，不抓屏、不发送输入、不运行 OCR，也不修改原图。它在输出目录（默认 `reports/screenshot-diagnosis/<文件名>/`，已被 git 忽略）生成打码后的预览图和 JSON 报告；退出码 `0` 表示画面可用，`2` 表示不可用或输入无法读取，报告仍会写出。默认对 `uid` 区域打码，可重复使用 `--mask` 追加 `chat`、`minimap`、`topbar` 或相对坐标矩形，只有确认图片不含隐私信息时才使用 `--no-mask`。不要把包含 UID、聊天或昵称的原始截图直接贴到公开 Issue。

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
- 真机 WGC 抓屏和默认的 Pynput/PyDirect 前台输入需要在普通用户的交互桌面会话中运行，运行时游戏需处于前台。实验性的 `PostMessage` 输入也有同样要求，且不能用于历练分类页签或自动战斗。受限沙箱、低权限子进程或无桌面的 CI 不能用于真机键鼠验证。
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
- 自更新安装包必须使用 Git 源构建：`pyappify.yml` 的每个 profile 都要配置与 `update.sources` 一致的公开 HTTPS `git_url`（本仓库为 `https://github.com/yiboTvT/ok-spa.git`），`.github/workflows/build.yml` 的打包步骤要保持 `use_git_url: true`。不要省略 `git_url` 或设置 `use_git_url: false`：Action 会改为打包本地单提交快照，删除快照仓库的 `origin` 并清空 `app.json` 的 `git_url`，生成的安装程序只能看到打包时的版本，启动器和软件内更新都会失效。`package_update: true` 为全量压缩包和新的 HTTP setup 提供基于 `pyappify-package.json` 的包更新路径，但不能修复从旧 setup 安装的离线 Git 快照。已发布的旧安装器不会自动获得构建配置修复，需手动安装一次修复后的安装包。
- 版本号约定：正式版标签用 `vX.Y`（也兼容三段 `vX.Y.Z`），例如 `v0.15`；正式版之后的测试版不换基础版本号，直接追加 `betaN`，例如 `v0.15beta1`、`v0.15beta2`，序号只增不重置。下一次正式版按最后一段递增（`v0.15` → `v0.16`）。工作流会把 `betaN` 标签自动标记为 GitHub Pre-release，默认自动更新只接收正式版；客户端启动时会修正 PyAppify 对测试版的比较与排序，使勾选测试版后能把它识别为基于同号正式版的更新。旧式 `v0.1.4-beta.1` 只作历史记录保留。
- 推送 `v*` 标签后，`.github/workflows/build.yml` 会运行测试，并固定使用 `ok-oldking/pyappify-action@b5cdc88a19d855e43e60810f1d93e1638f991323`（`version: v2.0.1`）打包。打包步骤设置 `build_setup: true`、`package_update: true`、`use_git_url: true`，生成原版 Git setup、带 `-http-update` 的 HTTP setup、全量 ZIP 和更新元数据。HTTP setup 将依赖与更新元数据记录在 `pyappify-package.json` 中，通过 HTTP 获取依赖和更新，不要求本机安装 Git/pip；两种 setup 使用不同的入口和卸载项，必须安装到独立目录。源码运行不会自动更新。
- 打包后、生成增量补丁前，工作流运行 `python test_http_setup.py pyappify_dist`。脚本确认原版 Git setup 含 Git 仓库与 pip，并检查 HTTP setup 不含 Git 仓库、入口文件与更新源完整、包清单与全量 ZIP 一致、文件哈希匹配；在管理员权限下还会启动安装后的探测入口，核对版本、profile、包更新模式与更新源。若在非管理员环境运行，脚本仍检查包内容，但跳过实际启动探测。
- 打包完成后，工作流会运行 `tools/build_incremental_updates.py`：读取本次全量包内的文件清单，通过 GitHub API 找到最近 10 个可用的旧版本发布，并用范围请求只读取旧全量包内的清单，为每个旧版本生成 `*-patch-<新版本>-from-<旧版本>.zip`。补丁包只包含新增和修改的文件及 `changes.json`；如果补丁不会比全量包小，则不为该版本写入补丁。生成的补丁和校验信息会写入更新索引的 `deltas`，并随 Release 一起发布。
- 发布步骤之前，工作流会运行 `tools/verify_release.py --dist pyappify_dist --index pyappify_dist/ok-spa-win32-Global-update.json --expect-version "<标签>"` 校验真正要上传的产物：更新索引与嵌入清单的版本一致、全量包和每个补丁的大小与 SHA-256 与索引相符、压缩包可读且清单列出的文件内容一致、没有混入 `configs/`、`logs/`、`reports/`、`screenshots/`、`cache/`、`site/` 等本机产物，并且每个补丁确实比全量包小。校验失败会让工作流在该步骤停止，不会发布。也可以用同一命令在本地检查 `pyappify_dist/` 中的构建结果。
- 现有 PyAppify 更新器会优先选择 `deltas` 中 `from` 与已安装版本清单一致的补丁包，下载后校验 SHA-256 和基础文件，再替换变更文件；校验失败或没有匹配补丁时自动回退到按需读取或全量下载。旧版本没有补丁条目也能正常更新，因此客户端无需另写一套更新器。`GitHub Mirror` 同样作用于补丁下载。
- 发布前应确认真实版本变更和可下载的 Release 资产，不要伪造版本号或随意创建标签。
- 从 GitHub 下载较慢时，用户可在关于页配置 GitHub Mirror；检查版本列表仍会访问 `api.github.com`。对应设置保存在 `configs/update_mirror.json`，也可用环境变量 `OK_SPA_UPDATE_MIRROR` 指定。
- 源码运行由 `src/dev_update_source.py` 接入同一套更新源检查体验：仅在 `pyappify.is_package_install()` 为假时，把发布包的更新源选择、Mirror 酱 CDK 校验／保存和版本列表查询适配到源码模式；选择保存在 `configs/dev_update_source.json`，可用 `PYAPPIFY_UPDATE_SOURCE=mirrorchyan` 与 `PYAPPIFY_MIRRORCHYAN_CDK` 覆盖。Mirror 酱版本查询使用与 `pyappify.yml` 一致的 `rid: yiboTvT_ok-spa` 和 `os: win`，不携带 CDK，不占用每日下载次数；查询失败时与发布包一样回退到 GitHub 列表。该适配只绕过 UI 的源码门禁，不伪装成已安装包，也不替换 `update_to_version`，所以源码升级仍由原有 Git 更新流程执行，不会下载或应用发布包。CDN 的未鉴权发布说明可能只是占位提示；不要提交包含 CDK 的本地配置。
- 发布前需在上游仓库配置 Actions Secret `MirrorChyanUploadToken`。Release 附件上传完成后，构建工作流会触发上传，将推荐给用户的 HTTP setup（`win/x64`）和全量 ZIP（`win`，架构留空）同步到 Mirror 酱的 `yiboTvT_ok-spa`。应用内更新使用 ZIP，补丁和更新索引保留在 GitHub；Release 正文末尾附有带来源标记的 Mirror 酱入口。发布说明由 `MirrorChyan/release-note-action` 从 Release 正文同步；修改 Release 正文触发 `release` 的 `edited` 事件，也可手动触发该工作流，而应用通过未携带 CDK 的版本接口读取说明时可能得到占位内容。
- GitHub 推送受限时，可使用 `gh api` 或等价的认证方式。不要为此改写提交历史或泄露凭据。

## 提交前检查

确认 `git status` 只包含预期的源码、测试、文案和文档修改，不提交运行产物或个人配置。运行 `tools/check.py` 或上面的三项独立检查，并确认中文和英文用户文档内容一致。许可证全文见 [`LICENSE`](https://github.com/yiboTvT/ok-spa/blob/main/LICENSE)，第三方来源和原始许可见 [`third_party/`](https://github.com/yiboTvT/ok-spa/tree/main/third_party)。
