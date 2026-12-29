<p align="center">
  <img src="icons/icon.png" width="148" height="148" alt="ok-spa icon">
</p>
<h1 align="center">ok-spa</h1>

<p align="center"><strong>A Windows desktop automation assistant for <em>Silver Palace</em></strong></p>

<p align="center">
  <a href="https://github.com/yiboTvT/ok-spa/releases/latest"><img src="https://img.shields.io/github/v/release/yiboTvT/ok-spa" alt="GitHub release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0--or--later-blue" alt="License: AGPL-3.0-or-later"></a>
  <a href="https://yibotvt.github.io/en/docs/getting-started/"><img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?logo=windows&logoColor=white" alt="Windows 10 / 11"></a>
</p>

<p align="center">QQ group <a href="https://qm.qq.com/q/gkZUCKG3x6"><strong>230128311</strong></a></p>

<p align="center"><strong>English</strong> · <a href="README_zh.md">简体中文</a></p>
<p align="center">
  <a href="https://yibotvt.github.io/en/">Official website</a> ·
  <a href="https://yibotvt.github.io/en/docs/getting-started/">Quick Start</a> ·
  <a href="https://github.com/yiboTvT/ok-spa/releases/latest">Latest release</a>
</p>

ok-spa turns repetitive in-game actions into tasks you can pause and stop at any time. It runs locally, recognizes what is on the screen, and operates the game with mouse and keyboard input. The full user guide, task reference, and FAQ are on the [official website](https://yibotvt.github.io/en/).

**We're looking for co-maintainers:** ok-spa depends on community participation to keep going. If you can contribute some time, we would love to have you help adapt to game updates, fix bugs, improve the interface and documentation, or assist with testing and answering user questions. Reach out through [GitHub Issues](https://github.com/yiboTvT/ok-spa/issues) or the [QQ group 230128311](https://qm.qq.com/q/gkZUCKG3x6) and tell us a little about your experience and where you would like to help.

> **Before you start:** Automation tools may violate the game's terms of service and lead to account penalties. Some tasks claim rewards or spend in-game resources, so review their settings first. The project is still in active development and has not been tested over long live sessions for every feature. Start with a read-only preview or a feature that is off by default.

## Download and get started

> **Installing this fork (ok-spa-global)?** Download the installer ending in `-http-update.exe` from its own [latest release](https://github.com/angelika3377/ok-spa-global/releases/latest) and run it; the official ok-spa is not needed. See [README.md](README.md#download-and-get-started) for details. The steps below are for the official ok-spa.

1. Download the latest Windows release from [Releases](https://github.com/yiboTvT/ok-spa/releases/latest), choosing the package that suits you:
    - **Recommended installer** (filename includes `-http-update`): fetches runtime dependencies and future updates over HTTP; no Git or local Python setup is required.
    - **Original installer**: uses a Git source and requires Git and pip on your machine.
    - **Portable package** (full archive): extract it completely to a writable folder before launching.
2. The two installers have separate shortcuts and uninstall entries: install them in separate folders and do not overwrite one with the other. Every release package provides the Python runtime and dependencies appropriate to its install method.
3. Launch and log in to the game, then open ok-spa. Opening the app neither starts the game nor takes over the foreground.
4. Follow [Quick Start](https://yibotvt.github.io/en/docs/getting-started/) on the official website to check your settings and run your first task.

[Already have a MirrorChyan CDK? Download from MirrorChyan](https://mirrorchyan.com/zh/projects?rid=yiboTvT_ok-spa&source=ok-spa-release)

> **Automatic updates:** Standalone release packages check for updates under About → App update. A saved, valid MirrorChyan CD-KEY prefers MirrorChyan and falls back to GitHub on failure; without one, updates use GitHub, optionally through a custom GitHub mirror and otherwise directly. A source checkout does not apply packaged self-updates. See [Settings and Configuration](https://yibotvt.github.io/en/docs/configuration/) for update options and notes.

## Features

The main capabilities are listed below. See [Tasks at a Glance](https://yibotvt.github.io/en/docs/tasks/) for full behavior, defaults, and limitations.

### Daily activities and resources

- **Daily Tasks**: run twelve independently switchable steps in your chosen order from a dedicated page: ordinary City Estate income; free rewards from 城中漫游, 侦探行令, and 阶段计划; Auto Training; the Coffeehouse services and gifts; plus off-by-default opening sign-in and mail claim-all. The page previews read-only by default, and training, sign-in, and mail are off by default. To include training, enable that step, choose a dungeon, and turn Read Only off. One failed step does not end the run: later independent steps still run. A compact marker beside each step row keeps whether it succeeded, failed, or was skipped, and the final message still starts with a "Step results" line; hover over a marker or its row to read why a step failed, was blocked, or only partly completed.
- **Auto Training**: after you choose a dungeon, it navigates there automatically, takes the highest unlocked difficulty, and can run until stamina runs out, for a fixed number of completed battles, or according to the configured claim multiplier. The standalone entry has no read-only mode: it actually spends stamina and claims rewards. It does not choose a party, buy stamina, or offer the weekly party flow.
- **City Estate Income**: reads the forecast, balance, and cooldown of ordinary income; it previews only and does not claim by default. With claiming on, it also collects finished assistance: it opens the report and presses Quick Assist, which sends the same characters out again.
- **Coffee Workshop**: navigates to the entrance and handles drink preparation, minigames, settlement, and reward claiming in Daily, Fast, and Peak modes. It never buys or refills stamina.
- **Redvine Card Game** navigates to the entrance and handles plays, discards, shop trades, and settlement. Campaign mode recognizes the continue prompt and the next challenge after a win. Rewards are skipped by default, so no 5 travel passes are spent, and it never selects "Redvine's End".
- **Auto Redeem Codes**: after a manual start, opens Settings > Account > Redemption Code, then enters and submits active online codes, four built-in codes, and an optional custom list. It verifies the field text before confirming and reports success only when the game explicitly shows a recognized success message. Rewards arrive through in-game mail. Requires the Simplified Chinese UI and a 16:9 foreground window.

> **Experimental feature note:** Auto Training currently has offline test coverage only and has not been verified in the live game. OCR sign-in and mail claim-all are off by default and have not yet been calibrated on the current live client.

### Background assistance

- **Combat Assistance**: includes Auto Battle, Auto Resolve, Auto Dodge, Auto Skill Dial (times `E` on Cynthia II's dial), and Auto F Prompts (finisher ring and quick-time discs). Enable Simplified Combat and Offensive Assist in the game first. By default, Auto Battle locks a target with a middle click and holds left click for combos, using `E` and `Q` when their icons light up; the lock button and automatic locking can be changed in task settings. If the combo is interrupted by a manual left click, right-click or `Shift`, Auto Battle presses and holds left again. Auto Resolve and Auto Dodge react to prompts automatically. It does not move your character, find paths, or switch characters.
- **Auto Login**: clicks `CLICK TO START` on the login title screen.
- **Auto Advance Story**: clicks advance prompts or sends Space when none is clickable; Skip Story is a separate setting and is off by default. When a dialogue offers exactly one answer, it presses F to choose it.
- **Auto Collect Clues**: clicks the currently visible clues, briefly moves the camera when searching is still active but no clue is visible, and clicks "End Observation" once everything has been collected; before clicking, it verifies the button itself contains the "End Observation" text so similar gold buttons on other screens, such as a monthly card shop, are not mistaken for it. On 16:9 it recognizes the screen title only in the upper-right corner to reduce background scanning load, falling back to the lower-right search prompt when the title is not recognized.

## How it runs

- All tasks target the Simplified Chinese game UI and a normally displayed 16:9 game window. Keep the game in the foreground while running and do not operate the game mouse or keyboard at the same time. Background trigger tasks are enabled by default; turn off any you do not need on the Tasks page.
- The Windows title bar shows whether ok-spa is currently running as administrator. With ordinary rights, click **Restart as administrator** beside the status and confirm the Windows User Account Control prompt; cancelling the prompt leaves the app running.
- In the default foreground mode, losing game focus automatically pauses automation and releases held keyboard keys and mouse buttons; returning to the game resumes it. A pause or stop triggered by `F9` or the UI (including the Stop button on the Daily Tasks page) immediately stops further clicks and retries from the running task and stays stopped until you resume it manually; returning focus does not restart it. A stopped daily run never sends a success notification. Minimizing or fully covering the game may stop frame updates, so it is not a substitute for Stop or pause. Pressing `F9` to start, pause, resume, or cancel a launch shows a system notification stating whether ok-spa is **On** or **Off**; clicking the run button in the window does not send this notification.
- **ChildSession** runs the game in a separate Windows session and sends input only there. Use **Expand preview** for manual control. The desktop defaults to 1080p, with an optional 720p switch for the next start. First setup requires administrator rights and a Windows account sign-in. See "Background operation in a child session" in [Settings and Configuration](https://yibotvt.github.io/en/docs/configuration/).
- The task leaves no claim record behind between runs and never refuses to run again because an earlier claim was unconfirmed. If a report says a [claim is unconfirmed](https://yibotvt.github.io/en/docs/estate/#claim-unconfirmed), check the balance and rewards in the game before deciding to run again.
- The interface follows the selected language. With Simplified Chinese selected, task names, setting descriptions and options, validation messages, task results, and run notifications are shown in Chinese; internal config values, logs, and saved reports remain in English.
- If the captured picture stays black for at least 5 seconds, the app switches to the next capture method by itself. The choice is saved and stays after a restart; you can change it back in the connection settings. See [Screen capture problems](docs/en/configuration.md#screen-capture-problems).
- Saved automatic, click, manual, and MCP screenshots, as well as images sent by notifications, have the nickname, UID and chat areas covered with solid black by default. Game recognition still uses the original frame. You can turn this off in Settings, but template captures are not masked and logs and reports are not redacted; check them before sharing.

See [Settings and Configuration](https://yibotvt.github.io/en/docs/configuration/) for details on input and capture compatibility, template management, and privacy settings.

## Official website and documentation

The [official website](https://yibotvt.github.io/en/) hosts the complete documentation in Chinese and English. Common entry points:

- Task guides: [Tasks at a Glance](https://yibotvt.github.io/en/docs/tasks/) · [Daily Tasks and Auto Training](https://yibotvt.github.io/en/docs/daily/) · [City Estate Income](https://yibotvt.github.io/en/docs/estate/) · [Coffee Workshop](https://yibotvt.github.io/en/docs/coffee/) · [Redvine Card Game](https://yibotvt.github.io/en/docs/cardgame/) · [Auto Redeem Codes](https://yibotvt.github.io/en/docs/redeem/)
- [Settings and Configuration](https://yibotvt.github.io/en/docs/configuration/): game path, display and input, templates, privacy mask, and updates
- [FAQ](https://yibotvt.github.io/en/docs/faq/): common questions, risk notes, and how to report feedback
- [Development and Release](https://yibotvt.github.io/en/docs/development/): running from source, testing, architecture boundaries, template adaptation, MCP debugging, and releases

Chinese documentation is available on the official website at [简体中文](https://yibotvt.github.io/). Sources live under [`docs/`](docs/).

## Feedback

Found a problem or have a feature suggestion? Reach us through [GitHub Issues](https://github.com/yiboTvT/ok-spa/issues) or the [QQ group 230128311](https://qm.qq.com/q/gkZUCKG3x6). When reporting a problem, include the ok-spa version, Windows version, game resolution, task name, and steps to reproduce, along with the relevant logs from `logs/`, or export the log archive directly on the Logs page: when a task stops on an exception ok-spa automatically saves the game frame to `screenshots/error/` and writes its path to the log; the error screenshot is packed into the exported archive together with the runtime environment, capture-health statistics and a redacted copy of the settings (redaction is best-effort, so review the archive before sharing). Mask UIDs, character names, and personal paths in screenshots.

## Run from source

Python 3.12 is required.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt --no-deps
.\.venv\Scripts\python.exe main_debug.py
```

Run tests, check localization files, and build the documentation strictly:

```powershell
.\.venv\Scripts\python.exe run_tests.py
.\.venv\Scripts\python.exe .agents\skills\ok-script-i18n\scripts\task_i18n_helper.py check --i18n i18n
.\.venv\Scripts\python.exe -m mkdocs build --strict
```

`tools/check.py` runs these checks together. See [Development and Release](https://yibotvt.github.io/en/docs/development/) and [`AGENTS.md`](AGENTS.md) for details.

## License and credits

ok-spa is licensed under the **GNU Affero General Public License v3.0 or later**. See [`LICENSE`](LICENSE).

Thanks to the projects and contributors that made this possible:

- [yiboTvT/ok-spa](https://github.com/yiboTvT/ok-spa): the original project this Global edition is built on, and its contributors; AGPL-3.0.
- [ok-script](https://github.com/ok-oldking/ok-script): automation framework and task runtime.
- [ok-script-app](https://github.com/ok-oldking/ok-script-app): project template and desktop app foundation.
- [OnnxOCR](https://github.com/ok-oldking/OnnxOCR): text recognition support.
- [PyQt-Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets): interface controls and themes.
- [silverpalace-auto](https://github.com/Gloaming02/silverpalace-auto): reference logic, strategies, and assets for Coffee Workshop and Redvine Card Game, MIT licensed.
- [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp): activity navigation rules and 51 navigation templates at 1920×1080 for Coffee Workshop and Redvine Card Game; training and daily reward flows, free hotel rewards, menu rewards, dialogue and clue work; steering and HUD recognition for the Royal Equestrian Tournament; recognition of the finisher ring and the F quick-time disc; the ideas of playing cards at 2.0x speed and of moving the pointer off the Discard button.
- [Els00Qan/ok-sp](https://github.com/Els00Qan/ok-sp): recognition used for skipping story dialogue.
- [Silver Palace Bureau](https://github.com/MurasakiYou/silver-palace-bureau): Hilbert's Hotel and Peak Service logic, the rules for Wax Seals and selling Informants, coffee templates and gift data for the English client, MIT licensed.
- [SilverCityGambler](https://github.com/1606835963aa/SilverCityGambler): bilingual Scarlet Gambit card list and scoring rules used to check the English effect texts and scores, AGPL-3.0.

Third-party sources, original licenses, and rights information for game artwork are under [`third_party/`](third_party/) and [`icons/README.md`](icons/README.md). App icons and game artwork are not covered by this project's AGPL license.

## Royal Equestrian Tournament (EN)

Open Recreational Pursuits or Activity Location, choose one of the four courses in the task settings and run the task. It checks the destination before Fast Travel. It approaches the organizer in up to three short steps and presses F only when the tournament prompt appears. You can also start the task facing the organizer. It presses F again when Take part is selected above Leave. It checks the course at each of the three steps, confirms both course screens and selects Ready with your current rider and mount. The loading timeout defaults to 180 seconds per step. You can also launch the task during a race. Keep the 16:9 game window in front. The experimental driver follows arrows and rails and uses Shift when stamina allows. After one race it dismisses Press anywhere to continue. Claim Rewards (25 Energy) is enabled by default. It checks the cost, balance and 25,000 reward before one claim attempt. It never retries an unconfirmed claim.

Steering and race HUD recognition are adapted from [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp). See the [credits](third_party/Xicheng-Z-ok-sp/NOTICE.md).
