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
- 固定截图模板统一走 `src/template_vision.py`：先按原模板、原阈值做普通彩色匹配，命中即原样返回；仅有未命中时才用灰度高通轮廓响应参与兜底，并只在 0.9～1.1 的轻微缩放范围内搜索。特征模板查询由 `RobustFeatureMixin` 接入，自定义预处理、掩码、内联模板和非默认匹配方法仍走 ok-script 原流程。咖啡工坊的定位与卡牌点数识别在低分时使用同一兜底，卡牌二进制字形本身不做灰度化。`src/battle_vision.py` 已有自己的稳健匹配，不改用此流程。新增模板或识别入口时应复用这些适配器，并补充原路径命中、缩放/亮度退化命中与负例测试。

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

### 离线截图诊断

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

- `pyappify.yml` 定义 Windows 独立包、随包 Python、图标和 GitHub Releases 更新源。`pyappify` 是运行时组件，本地没有独立打包 CLI，不支持 `python -m pyappify`。
- 版本号约定：正式版标签用 `vX.Y`（也兼容三段 `vX.Y.Z`），例如 `v0.15`；正式版之后的测试版不换基础版本号，直接追加 `betaN`，例如 `v0.15beta1`、`v0.15beta2`，序号只增不重置。下一次正式版按最后一段递增（`v0.15` → `v0.16`）。工作流会把 `betaN` 标签自动标记为 GitHub Pre-release，默认自动更新只接收正式版；客户端启动时会修正 PyAppify 对测试版的比较与排序，使勾选测试版后能把它识别为基于同号正式版的更新。旧式 `v0.1.4-beta.1` 只作历史记录保留。
- 推送 `v*` 标签后，`.github/workflows/build.yml` 会运行测试，并通过 `ok-oldking/pyappify-action@master` 打包。工作流会发布全量压缩包、安装程序和更新描述等资产，客户端据此自动更新。源码运行不会自动更新。
- 打包完成后，工作流会运行 `tools/build_incremental_updates.py`：读取本次全量包内的文件清单，通过 GitHub API 找到最近 10 个可用的旧版本发布，并用范围请求只读取旧全量包内的清单，为每个旧版本生成 `*-patch-<新版本>-from-<旧版本>.zip`。补丁包只包含新增和修改的文件及 `changes.json`；如果补丁不会比全量包小，则不为该版本写入补丁。生成的补丁和校验信息会写入更新索引的 `deltas`，并随 Release 一起发布。
- 发布步骤之前，工作流会运行 `tools/verify_release.py --dist pyappify_dist --index pyappify_dist/ok-spa-win32-Global-update.json --expect-version "<标签>"` 校验真正要上传的产物：更新索引与嵌入清单的版本一致、全量包和每个补丁的大小与 SHA-256 与索引相符、压缩包可读且清单列出的文件内容一致、没有混入 `configs/`、`logs/`、`reports/`、`screenshots/`、`cache/`、`site/` 等本机产物，并且每个补丁确实比全量包小。校验失败会让工作流在该步骤停止，不会发布。也可以用同一命令在本地检查 `pyappify_dist/` 中的构建结果。
- 现有 PyAppify 更新器会优先选择 `deltas` 中 `from` 与已安装版本清单一致的补丁包，下载后校验 SHA-256 和基础文件，再替换变更文件；校验失败或没有匹配补丁时自动回退到按需读取或全量下载。旧版本没有补丁条目也能正常更新，因此客户端无需另写一套更新器。`GitHub Mirror` 同样作用于补丁下载。
- 发布前应确认真实版本变更和可下载的 Release 资产，不要伪造版本号或随意创建标签。
- 从 GitHub 下载较慢时，用户可在关于页配置 GitHub Mirror；检查版本列表仍会访问 `api.github.com`。对应设置保存在 `configs/update_mirror.json`，也可用环境变量 `OK_SPA_UPDATE_MIRROR` 指定。
- MirrorChyan 发布为可选功能，需要申请资源 ID 并配置 `vars.MIRRORCHYAN_RID` 与 `secrets.MirrorChyanUploadToken`。目前尚未开通，未配置时相关上传工作流会自动跳过。
- GitHub 推送受限时，可使用 `gh api` 或等价的认证方式。不要为此改写提交历史或泄露凭据。

## 提交前检查

确认 `git status` 只包含预期的源码、测试、文案和文档修改，不提交运行产物或个人配置。运行 `tools/check.py` 或上面的三项独立检查，并确认中文和英文用户文档内容一致。许可证全文见 [`LICENSE`](https://github.com/yiboTvT/ok-spa/blob/main/LICENSE)，第三方来源和原始许可见 [`third_party/`](https://github.com/yiboTvT/ok-spa/tree/main/third_party)。
