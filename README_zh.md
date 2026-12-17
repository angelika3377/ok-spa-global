<img src="icons/icon.png" width="148" alt="ok-spa 图标">

# ok-spa

**《白银之城》Windows 桌面自动化助手**

[中文文档](https://yibotvt.github.io/ok-spa/) · [English](README.md) · [下载最新版本](https://github.com/yiboTvT/ok-spa/releases/latest)

ok-spa 将游戏中的重复操作整理成可以随时暂停和停止的任务。应用在本机运行，通过识别屏幕画面，用鼠标和键盘完成操作。

> **使用前请留意：** 自动化工具可能违反游戏用户协议并导致账号处罚。部分任务会领取奖励或消耗游戏内资源，请先检查任务设置。项目仍在持续开发，尚未完成所有任务的完整真机长期测试，建议从只读预览或默认关闭的功能开始。

## 功能概览

**日常与资源**

- **一键日常**：从游戏主界面运行已经接入的日常模块，目前只包含城市地产普通收益。默认只读预览，每次运行保存报告。
- **城市地产收益**：读取普通收益的预告、余额和冷却。默认只查看、不领取，确认读数后可自行开启领取。
- **咖啡工坊**：进入营业界面后启动，支持日常、速刷、峰值模式，自动制作饮品、处理小游戏、结算并领取奖励。不会购买或补充体力。
- **红藤卡牌**：进入玩法界面后启动，自动识别手牌并出牌、弃牌、处理局内商店交易和结算。默认跳过奖励，不消耗 5 行程，也不会选择「红藤尽头」。

**常驻辅助**

- **辅助战斗**：包括自动战斗、自动化解和自动闪避。需要先在游戏内开启简化战斗和进攻辅助；不会移动角色、寻路、选择目标或释放主动技能。
- **自动登录**：在登录标题界面点击 `CLICK TO START`。
- **自动跳过剧情**：识别跳过按钮并确认，开启后会跳过遇到的剧情内容。
- **自动收集线索**：在线索收集界面逐个点击当前可见的线索图标。同一类线索可能有多种外观，每次可能出现 1～5 个或更多，任务会按画面实际数量处理。

所有任务面向简体中文游戏界面和前台 16:9 画面。常驻触发任务默认开启，不需要的功能可以在任务页分别关闭。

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
- [SilverPalaceQuickLaunch](https://github.com/WGecy/SilverPalaceQuickLaunch)：快速启动握手方案参考，MIT 许可。

第三方来源、原始许可和游戏美术素材的权利说明见 [`third_party/`](third_party/) 与 [`icons/README.md`](icons/README.md)。应用图标与游戏素材不适用本项目的 AGPL 许可。
