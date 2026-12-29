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

## 下载与开始

> **要安装本分支（ok-spa-global，国际服）？** 直接从本仓库的[最新发布页](https://github.com/angelika3377/ok-spa-global/releases/latest)下载文件名以 `-http-update.exe` 结尾的安装程序并运行即可，无需先安装官方 ok-spa。详见 [README.md](README.md#download-and-get-started)。以下步骤适用于官方 ok-spa。

1. 从 [Releases](https://github.com/yiboTvT/ok-spa/releases/latest) 下载最新版 Windows 发布包，按需选择：
    - **推荐安装版**（文件名带 `-http-update`）：通过 HTTP 获取运行依赖和后续更新，无需安装 Git 或配置 Python 环境。
    - **原有安装版**：使用 Git 源，依赖本机 Git 与 pip。
    - **便携包**（全量压缩包）：完整解压到有写入权限的目录后再启动。
2. 两种安装程序的入口和卸载项不同，请分别安装到独立目录，不要相互覆盖。各发布包均已按各自方式提供运行所需的 Python 与依赖。
3. 启动游戏并登录，再打开 ok-spa。应用不会自动启动游戏，也不会主动抢占前台。
4. 按照官网的[快速开始](https://yibotvt.github.io/docs/getting-started/)检查设置并运行第一个任务。

[已有 Mirror酱 CDK？前往 Mirror 酱 高速下载](https://mirrorchyan.com/zh/projects?rid=yiboTvT_ok-spa&source=ok-spa-release)

> **自动更新：** 独立发布包可在「关于」页选择 GitHub Releases 或 Mirror 酱作为更新源，使用 Mirror 酱下载需要有效的 CDK。源码运行不会应用发布包自更新。更新选项与注意事项见官网的[版本更新](https://yibotvt.github.io/docs/configuration/)。

## 功能概览

主要能力如下，完整行为、默认值与限制见官网的[任务一览](https://yibotvt.github.io/docs/tasks/)。

### 日常与资源

- **日常任务**：在独立页面按自选顺序执行九个可独立开关的步骤：城市地产普通收益，城中漫游、侦探行令和阶段计划的免费奖励，自动历练、咖啡工坊（英文客户端），以及默认关闭的开幕签到和邮件一键领取。页面默认只读；历练、开幕签到和邮件也默认关闭。要把历练排入日常，需开启该步骤、选好副本并关闭只读。
- **自动历练**：选择副本后自动前往并挑战最高已解锁难度，支持刷到体力不足、完成固定次数或按配置的领奖倍率运行。独立入口没有只读模式，会实际消耗体力并领取奖励；不会自动选择队伍、购买体力或提供周本流程。
- **城市地产收益**：读取普通收益的预告、余额和冷却，默认只预览、不领取。开启领取后，还会领取已完成的协助：打开协助报告并点击「一键协助」，让原来的角色继续协助。
- **咖啡工坊**：自动前往并完成饮品制作、小游戏、结算和领奖，支持日常、速刷、峰值模式；不会购买或补充体力。
- **红藤卡牌**：自动前往并完成出牌、弃牌、商店交易和结算；默认跳过奖励，不消耗 5 行程，也不会选择「红藤尽头」。

> **实验性功能提示：** 自动历练目前仅有离线测试，尚未完成真实游戏验证；OCR 签到与邮件一键领取默认关闭，也尚未完成当前客户端的实机校准。

### 常驻辅助

- **辅助战斗**：包含自动战斗、自动化解、自动闪避、自动技能表盘（馨西亚二世的 `E` 时机）和自动 F 提示（红圈追击与圆盘 QTE），需先在游戏内开启简化战斗和进攻辅助。自动战斗默认中键锁定后按住左键连击，并在 `E`、`Q` 图标亮起时释放技能，锁定方式可在任务设置中调整；自动化解与自动闪避会自动响应提示。不会移动角色、寻路或切换角色。
- **自动登录**：在登录标题界面点击 `CLICK TO START`。
- **自动推进剧情**：自动点击推进提示，无可点击提示时用空格继续；自动跳过剧情需另行开启，默认关闭。
- **自动收集线索**：自动点击当前可见的线索，寻找中暂无线索时短暂移动镜头继续搜索，全部收集后点击「结束观察」。

## 运行说明

- 所有任务面向简体中文游戏界面和正常显示的 16:9 游戏画面。运行时请保持游戏在前台，不要同时操作游戏键鼠；常驻触发任务默认开启，不需要的功能可在任务页分别关闭。
- Windows 标题栏会显示 ok-spa 当前是否以管理员身份运行。以普通权限运行时，可点状态旁的「以管理员重启」并确认 Windows 的用户账户控制提示；取消授权不会关闭应用。
- 默认前台模式下，游戏失去焦点时 ok-spa 会自动暂停并释放按住的键鼠，回到游戏后继续；手动按 `F9` 或界面暂停后，需手动恢复。最小化或完全遮挡游戏可能导致画面停止刷新，不能代替停止或暂停。
- 领取类操作可能因结果无法确认而暂停，并在你核对前阻止再次领取；处理方法见[领取守卫说明](https://yibotvt.github.io/docs/estate/#claim-guard)。
- 应用界面会跟随语言设置切换。使用简体中文界面时，任务名称、设置说明与选项、参数校验提示、任务结果和运行通知均显示中文；内部配置值、日志以及保存的报告仍保持英文。
- 抓屏画面持续全黑至少 5 秒时，会自动切换到下一个抓屏方式。选择会保存，重启后仍然生效，可在连接设置里改回。详见[设置与配置](docs/configuration.md)。
- 保存的自动截图、点击截图、手动截图、MCP 截图，以及通知外发的图片默认对顶部栏（昵称/货币）、UID/水印和聊天框打马赛克；游戏识别仍使用原始画面。可在设置中关闭或调整区域，但模板采集不会打码，日志与报告也未脱敏，分享前请自行检查。

更详细的输入与抓屏兼容性、模板管理和隐私设置见官网的[设置与配置](https://yibotvt.github.io/docs/configuration/)。

## 官网与文档

[官网](https://yibotvt.github.io/)提供完整的中英文文档。常用入口：

- 任务指南：[任务一览](https://yibotvt.github.io/docs/tasks/) · [日常任务与自动历练](https://yibotvt.github.io/docs/daily/) · [城市地产收益](https://yibotvt.github.io/docs/estate/) · [咖啡工坊](https://yibotvt.github.io/docs/coffee/) · [红藤卡牌](https://yibotvt.github.io/docs/cardgame/)
- [设置与配置](https://yibotvt.github.io/docs/configuration/)：游戏路径、画面与输入、模板管理、隐私遮罩、版本更新
- [常见问题](https://yibotvt.github.io/docs/faq/)：使用疑问、风险说明与反馈方式
- [开发与发布](https://yibotvt.github.io/docs/development/)：源码运行、测试、模板适配、MCP 调试与发布流程

英文文档位于官网的 [English](https://yibotvt.github.io/en/) 页面，文档源文件在 [`docs/`](docs/)。

## 问题与反馈

遇到问题或有功能建议，可以通过 [GitHub Issues](https://github.com/yiboTvT/ok-spa/issues) 或 [QQ 交流群 230128311](https://qm.qq.com/q/gkZUCKG3x6) 反馈。提交问题时请说明 ok-spa 版本、Windows 版本、游戏分辨率、任务名称和复现步骤，并附上 `logs/` 目录中的相关日志；截图请遮挡 UID、角色名和个人路径。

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

- [yiboTvT/ok-spa](https://github.com/yiboTvT/ok-spa)：本国际服版本所基于的原项目及其贡献者，AGPL-3.0 许可。
- [ok-script](https://github.com/ok-oldking/ok-script)：自动化框架与任务运行时。
- [ok-script-app](https://github.com/ok-oldking/ok-script-app)：项目模板与桌面应用基础。
- [OnnxOCR](https://github.com/ok-oldking/OnnxOCR)：文字识别支持。
- [PyQt-Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets)：界面控件与主题。
- [silverpalace-auto](https://github.com/Gloaming02/silverpalace-auto)：咖啡工坊与红藤卡牌的逻辑、策略及素材参考，MIT 许可。
- [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp)：咖啡工坊与红藤卡牌的活动导航规则及 51 张 1920×1080 导航识别模板参考；历练与每日奖励流程、旅馆免费奖励、菜单奖励、对话与线索；赛马的转向与界面识别；红圈 F 追击与 F 圆盘 QTE 的识别方法；红藤两倍速出牌与弃牌后移开鼠标的思路。
- [Els00Qan/ok-sp](https://github.com/Els00Qan/ok-sp)：跳过剧情对话所用的识别方法。
- [Silver Palace Bureau](https://github.com/MurasakiYou/silver-palace-bureau)：英文客户端的希尔伯特旅馆与咖啡高峰逻辑、火漆印章与出售知情者的规则、咖啡模板和礼物数据，MIT 许可。
- [SilverCityGambler](https://github.com/1606835963aa/SilverCityGambler)：用于核对英文效果文本与计分的红藤秘弈双语卡牌表和计分规则，AGPL-3.0 许可。

第三方来源、原始许可和游戏美术素材的权利说明见 [`third_party/`](third_party/) 与 [`icons/README.md`](icons/README.md)。应用图标与游戏素材不适用本项目的 AGPL 许可。
