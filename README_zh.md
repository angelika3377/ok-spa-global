<p align="center">
  <img src="icons/icon.png" width="148" height="148" alt="ok-spa 图标">
</p>
<h1 align="center">ok-spa</h1>

<p align="center">QQ 交流群 <a href="https://qm.qq.com/q/gkZUCKG3x6"><strong>230128311</strong></a></p>

<p align="center"><strong>《白银之城》Windows 桌面自动化助手</strong></p>

<p align="center">
  <a href="https://github.com/yiboTvT/ok-spa/releases/latest"><img src="https://img.shields.io/github/v/release/yiboTvT/ok-spa" alt="GitHub release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0--or--later-blue" alt="License: AGPL-3.0-or-later"></a>
  <a href="https://yibotvt.github.io/docs/getting-started/"><img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?logo=windows&logoColor=white" alt="Windows 10 / 11"></a>
</p>

<p align="center"><a href="README_en.md">English</a> · <strong>简体中文</strong></p>
<p align="center">
  <a href="https://yibotvt.github.io/">官网</a> ·
  <a href="https://yibotvt.github.io/docs/getting-started/">快速开始</a> ·
  <a href="https://github.com/yiboTvT/ok-spa/releases/latest">下载最新版本</a>
</p>

ok-spa 将游戏中的重复操作整理成可以随时暂停和停止的任务。应用在本机运行，通过识别屏幕画面，用鼠标和键盘完成操作。完整的使用指南、任务说明和常见问题都在[官网](https://yibotvt.github.io/)。

> **使用前请留意：** 自动化工具可能违反游戏用户协议并导致账号处罚。部分任务会领取奖励或消耗游戏内资源，请先检查任务设置。项目仍在持续开发，尚未完成所有任务的完整真机长期测试，建议从只读预览或默认关闭的功能开始。

## 功能概览

### 日常与资源

- **日常任务**：在侧栏独立的「日常任务」页按自选顺序运行七个可独立开关、拖动排序的步骤：自动历练（默认关闭）、城市地产普通收益，以及城中漫游、侦探行令、阶段计划的免费奖励（移植自 ok-sp）。默认只读预览，每次运行都会保存报告；启用历练后需关闭只读并选好副本，否则页面会提示补齐设置并禁止启动。可选的 OCR 开幕签到与邮件一键领取章节默认关闭，尚未完成当前客户端的真机校准；所有领取共用失败即锁定守卫。
- **自动历练**：保留独立的手动任务入口和自己的配置，同时也作为日常任务页的第七步运行。选择副本分类和普通副本后（默认「暂未选择」不会运行），任务会自动前往副本、选择最高已解锁难度，并按刷到体力不足、固定完成轮数或配置的领奖倍率运行，同时核对账单、倍率与奖励回执。独立入口没有只读模式，启动后会实际消耗体力并领取奖励；日常页中的历练受只读预览约束，默认跳过。它不会选择队伍、购买体力，也不提供周本搭档流程。目前仅有离线测试，尚未完成真实游戏验证。
- **城市地产收益**：读取普通收益的预告、余额和冷却。默认只查看、不领取，确认读数后可自行开启领取。
- **咖啡工坊**：可从大世界或主菜单自动前往入口并进入营业界面；已在营业界面时直接开始。支持日常、速刷、峰值模式，自动制作饮品、处理小游戏、结算并领取奖励。不会购买或补充体力。
- **红藤卡牌**：可从大世界或主菜单自动前往入口；已在玩法界面时直接开始并沿用已有进度。自动识别手牌并出牌、弃牌、处理局内商店交易和结算。默认跳过奖励，不消耗 5 行程，也不会选择「红藤尽头」。出牌与商店策略已与上游 v1.0.14 同步：支持多步模拟规划、两次出牌收尾判断，并优先升级常用牌型。

### 常驻辅助

- **辅助战斗**：包括自动战斗、自动化解和自动闪避。需要先在游戏内开启简化战斗和进攻辅助。自动战斗默认在新战斗中按一次鼠标中键锁定，再按住左键连击；可在任务设置中更改锁定键或关闭自动锁定。不会移动角色、寻路或释放主动技能。
- **自动登录**：在登录标题界面点击 `CLICK TO START`。
- **自动推进剧情**：默认识别推进提示并点击，缺少可点击提示时发送空格键推进对话。需要自动跳过时，再到任务设置中开启「跳过剧情」；该开关默认关闭，开启后才会点击跳过按钮和确认框。
- **自动收集线索**：在线索收集界面逐个点击当前可见的线索图标，按画面实际数量处理同一线索的多种外观。仍在寻找线索但没有可见线索时，会按住 `S` 短暂移动镜头并等画面稳定后继续识别，右下角的寻找线索操作提示也可作为界面判定。线索全部消失后，自动点击右下角的「结束观察」完成收集，兼容单按钮和「继续观察／结束观察」双按钮布局；连续点击间隔可在任务设置中调整。

## 运行说明

- 所有任务面向简体中文游戏界面和正常显示的 16:9 游戏画面，默认使用 `Pynput`（回退 `PyDirect`）发送真实前台键鼠输入。运行任务时请保持游戏在前台，不要同时手动操作游戏键鼠；常驻触发任务默认开启，不需要的功能可在任务页分别关闭。
- 每次发送输入前，任务会以只读方式确认自身未停止、游戏窗口有效且执行器未暂停；当游戏实际位于前台时，还会确认用户没有按住修饰键或鼠标键。
- 领取类操作在点击前写入本地守卫文件，只有画面确认结果后才清除；无法确认时保留记录并阻止下一次领取。
- 应用界面会跟随语言设置切换。使用简体中文界面时，任务名称、设置说明与选项、参数校验提示、任务结果和运行通知均显示中文；内部配置值、日志以及保存的报告仍保持英文，便于排查问题并兼容已有配置。
- 截图模板匹配先用原始模板按原阈值识别；只有直接匹配不到时，才尝试对偏暗、偏亮画面和轻微缩放更稳健的灰度轮廓匹配。原有模板、点击位置和任务触发条件保持不变。

任务图标、设置搜索、通知凭据遮蔽和模板分组等界面说明见官网的[设置与配置](https://yibotvt.github.io/docs/configuration/)。

## 下载与开始

1. 从 [Releases](https://github.com/yiboTvT/ok-spa/releases/latest) 下载最新版 Windows 安装程序或全量压缩包。
2. 安装程序按向导完成安装；压缩包请完整解压到有写入权限的目录后再启动。发布包已包含运行所需的 Python 和依赖。
3. 启动游戏并登录，再打开 ok-spa。应用不会自动启动游戏，也不会主动抢占前台。
4. 按照官网的[快速开始](https://yibotvt.github.io/docs/getting-started/)检查设置并运行第一个任务。

第一次使用建议先花几分钟阅读官网的[任务一览](https://yibotvt.github.io/docs/tasks/)，了解每个任务从哪里启动、会做什么，以及哪些功能会领取奖励或消耗资源。

## 官网与文档

[官网](https://yibotvt.github.io/)提供完整的中英文使用文档，常用入口：

- [官网首页](https://yibotvt.github.io/)：项目介绍与文档总览
- [快速开始](https://yibotvt.github.io/docs/getting-started/)：安装、首次运行、暂停与停止
- [设置与配置](https://yibotvt.github.io/docs/configuration/)：游戏路径、画面与输入、模板分组、版本更新
- [任务一览](https://yibotvt.github.io/docs/tasks/)：全部任务及默认行为
- [常见问题](https://yibotvt.github.io/docs/faq/)：使用疑问、风险说明与反馈方式
- 任务详解：[日常任务与自动历练](https://yibotvt.github.io/docs/daily/) · [城市地产收益](https://yibotvt.github.io/docs/estate/) · [咖啡工坊](https://yibotvt.github.io/docs/coffee/) · [红藤卡牌](https://yibotvt.github.io/docs/cardgame/)
- [开发与发布](https://yibotvt.github.io/docs/development/)：源码运行、测试、模板适配、MCP 调试和发布流程

英文文档位于官网的 [English](https://yibotvt.github.io/en/) 页面，文档源文件在 [`docs/`](docs/)。

## 问题与反馈

遇到问题或有功能建议，可以通过 [GitHub Issues](https://github.com/yiboTvT/ok-spa/issues) 或 [QQ 交流群 230128311](https://qm.qq.com/q/gkZUCKG3x6) 反馈。提交问题时请说明 ok-spa 版本、Windows 版本、游戏分辨率、任务名称和复现步骤，并附上 `logs/` 目录中的相关日志；截图请遮挡 UID、角色名和个人路径。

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

`tools/check.py` 会一起执行上述检查。更多说明见[开发与发布](https://yibotvt.github.io/docs/development/)和 [`AGENTS.md`](AGENTS.md)。

## 许可证与致谢

本项目以 **GNU Affero General Public License v3.0 或更高版本** 开源，详见 [`LICENSE`](LICENSE)。

感谢以下项目与贡献者：

- [ok-script](https://github.com/ok-oldking/ok-script)：自动化框架与任务运行时。
- [ok-script-app](https://github.com/ok-oldking/ok-script-app)：项目模板与桌面应用基础。
- [OnnxOCR](https://github.com/ok-oldking/OnnxOCR)：文字识别支持。
- [PyQt-Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets)：界面控件与主题。
- [silverpalace-auto](https://github.com/Gloaming02/silverpalace-auto)：咖啡工坊与红藤卡牌的逻辑、策略及素材参考，MIT 许可。
- [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp)：咖啡工坊与红藤卡牌的大世界/主菜单活动导航规则及 51 张 1920×1080 导航识别模板参考。

第三方来源、原始许可和游戏美术素材的权利说明见 [`third_party/`](third_party/) 与 [`icons/README.md`](icons/README.md)。应用图标与游戏素材不适用本项目的 AGPL 许可。
