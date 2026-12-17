<img src="icons/icon.png" width="148" alt="ok-spa 图标">

# ok-spa

**《白银之城》Windows 桌面自动化助手**

[中文文档](https://yibotvt.github.io/ok-spa/) · [English](README_en.md) · [下载最新版本](https://github.com/yiboTvT/ok-spa/releases/latest)

ok-spa 将游戏中的重复操作整理成可以随时暂停和停止的任务。应用在本机运行，通过识别屏幕画面，用鼠标和键盘完成操作。

> **使用前请留意：** 自动化工具可能违反游戏用户协议并导致账号处罚。部分任务会领取奖励或消耗游戏内资源，请先检查任务设置。项目仍在持续开发，尚未完成所有任务的完整真机长期测试，建议从只读预览或默认关闭的功能开始。

## 功能概览

**日常与资源**

- **一键日常**：从游戏主界面运行已接入的日常模块：城市地产普通收益，以及城中漫游、侦探行令、阶段计划的免费奖励（移植自 ok-sp）。另有默认关闭的可选 OCR 开幕签到与邮件一键领取章节，待真实界面校准；所有领取共用失败即锁定守卫。默认只读预览；奖励总开关与每个章节各有独立开关，可只执行指定的部分；每次运行保存报告。
- **城市地产收益**：读取普通收益的预告、余额和冷却。默认只查看、不领取，确认读数后可自行开启领取。
- **咖啡工坊**：可从大世界或主菜单自动前往入口并进入营业界面；已在营业界面时直接开始。支持日常、速刷、峰值模式，自动制作饮品、处理小游戏、结算并领取奖励。不会购买或补充体力。
- **红藤卡牌**：可从大世界或主菜单自动前往入口；已在玩法界面时直接开始并沿用已有进度。自动识别手牌并出牌、弃牌、处理局内商店交易和结算。默认跳过奖励，不消耗 5 行程，也不会选择「红藤尽头」。出牌与商店策略已与上游 v1.0.14 同步：支持多步模拟规划、两次出牌收尾判断，并优先升级常用牌型。

**常驻辅助**

- **辅助战斗**：包括自动战斗、自动化解和自动闪避。需要先在游戏内开启简化战斗和进攻辅助。自动战斗默认在新战斗中按一次鼠标中键锁定，再按住左键连击；可在任务设置中更改锁定键或关闭自动锁定。不会移动角色、寻路或释放主动技能。
- **自动登录**：在登录标题界面点击 `CLICK TO START`。
- **自动推进剧情**：默认识别推进提示并点击，缺少可点击提示时发送空格键推进对话。需要自动跳过时，再到任务设置中开启「跳过剧情」；该开关默认关闭，开启后才会点击跳过按钮和确认框。
- **自动收集线索**：在线索收集界面逐个点击当前可见的线索图标。同一类线索可能有多种外观，每次可能出现 1～5 个或更多，任务会按画面实际数量处理；可用任务设置中的线索点击间隔调整连续点击线索的节奏，线索全部消失后，点击右下角的「结束观察」完成收集。

所有任务面向简体中文游戏界面和前台 16:9 画面。常驻触发任务默认开启，不需要的功能可以在任务页分别关闭。

每次发送输入前，任务会以只读方式确认自身未停止、游戏仍在前台且用户没有按住修饰键或鼠标键；领取类操作在点击前写入本地守卫文件，只有画面确认结果后才清除，无法确认时保留记录并阻止下一次领取。

应用界面会跟随语言设置切换。使用简体中文界面时，任务名称、设置说明与选项、参数校验提示、任务结果和运行通知均显示中文；内部配置值、日志以及保存的报告仍保持英文，便于排查问题并兼容已有配置。

截图模板匹配会先用原始模板按原阈值识别；只有直接匹配不到时，才尝试对偏暗、偏亮画面和轻微缩放更稳健的灰度轮廓匹配。原有模板、点击位置和任务触发条件保持不变。

## 下载与开始

1. 从 [Releases](https://github.com/yiboTvT/ok-spa/releases/latest) 下载最新版 Windows 安装程序或全量压缩包。
2. 安装程序按向导完成安装；压缩包请完整解压到有写入权限的目录后再启动。发布包已包含运行所需的 Python 和依赖。
3. 启动游戏并登录，再打开 ok-spa。应用不会自动启动游戏，也不会主动抢占前台。
4. 按照[快速开始](https://yibotvt.github.io/ok-spa/getting-started/)检查设置并运行第一个任务。

建议先花几分钟阅读[任务一览](https://yibotvt.github.io/ok-spa/tasks/)，了解每个任务从哪里启动、会做什么，以及哪些功能会领取奖励或消耗资源。

## 文档

- [快速开始](https://yibotvt.github.io/ok-spa/getting-started/)：安装、首次运行、暂停与停止
- [设置与配置](https://yibotvt.github.io/ok-spa/configuration/)：游戏路径、画面与输入、模板分组、版本更新
- [任务一览](https://yibotvt.github.io/ok-spa/tasks/)：全部任务及默认行为
- 任务详解：[一键日常](https://yibotvt.github.io/ok-spa/daily/) · [城市地产收益](https://yibotvt.github.io/ok-spa/estate/) · [咖啡工坊](https://yibotvt.github.io/ok-spa/coffee/) · [红藤卡牌](https://yibotvt.github.io/ok-spa/cardgame/)
- [开发与发布](https://yibotvt.github.io/ok-spa/development/)：源码运行、测试、模板适配、MCP 调试和发布流程

英文文档位于 [English](https://yibotvt.github.io/ok-spa/en/)，文档源文件在 [`docs/`](docs/)。

## 自动更新

独立发布包支持应用内更新。发布页提供匹配当前版本的增量补丁时，客户端会优先下载 `*-patch-*.zip`，只替换变更文件；没有匹配补丁或校验失败时自动回退到按需或全量更新。更新包由 `ok-oldking/pyappify` 校验和应用，源码运行不会自更新。

## 从源码运行

需要 Python 3.12。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt --no-deps
.\.venv\Scripts\python.exe main_debug.py
```

运行测试、检查文案和严格构建文档：

```powershell
.\.venv\Scripts\python.exe run_tests.py
.\.venv\Scripts\python.exe .agents\skills\ok-script-i18n\scripts\task_i18n_helper.py check --i18n i18n
.\.venv\Scripts\python.exe -m mkdocs build --strict
```

`tools/check.py` 会一起执行上述检查。更多说明见[开发与发布](docs/development.md)和 [`AGENTS.md`](AGENTS.md)。

## 许可证与致谢

本项目以 **GNU Affero General Public License v3.0 或更高版本** 开源，详见 [`LICENSE`](LICENSE)。

感谢以下项目与贡献者：

- [ok-script](https://github.com/ok-oldking/ok-script)：自动化框架与任务运行时。
- [ok-script-app](https://github.com/ok-oldking/ok-script-app)：项目模板与桌面应用基础。
- [OnnxOCR](https://github.com/ok-oldking/OnnxOCR)：文字识别支持。
- [PyQt-Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets)：界面控件与主题。
- [silverpalace-auto](https://github.com/Gloaming02/silverpalace-auto)：咖啡工坊与红藤卡牌的逻辑、策略及素材参考，MIT 许可。
- [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp)：咖啡工坊与红藤卡牌的大世界/主菜单活动导航规则及 51 张 1920×1080 导航识别模板参考。
- [SilverPalaceQuickLaunch](https://github.com/WGecy/SilverPalaceQuickLaunch)：快速启动握手方案参考，MIT 许可。

第三方来源、原始许可和游戏美术素材的权利说明见 [`third_party/`](third_party/) 与 [`icons/README.md`](icons/README.md)。应用图标与游戏素材不适用本项目的 AGPL 许可。
