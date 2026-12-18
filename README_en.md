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

> **Before you start:** Automation tools may violate the game's terms of service and lead to account penalties. Some tasks claim rewards or spend in-game resources, so review their settings first. The project is still in active development and has not been tested over long live sessions for every feature. Start with a read-only preview or a feature that is off by default.

## Features

### Daily activities and resources

- **Daily Tasks**: run seven independently switchable steps in your chosen order from the dedicated **Daily Tasks** sidebar page (drag the handles to reorder): Auto Training (off by default), ordinary City Estate income, plus the free rewards on 城中漫游, 侦探行令, and 阶段计划 (ported from ok-sp). It previews read-only by default and saves a report for every run. To include training, switch off Read Only and choose a dungeon; otherwise the page explains what is missing and will not start. The optional OCR sign-in and mail claim-all sections are off by default pending live calibration and share the fail-closed claim guard.
- **Auto Training**: the separate manual task entry and its own settings are retained, and the same feature is also the seventh step on the Daily Tasks page. After picking a dungeon category and an ordinary dungeon (the default `暂未选择` does not run), it navigates to the dungeon, takes the highest unlocked difficulty, and runs until stamina runs out, for a fixed completed-round target, or according to the configured claim multiplier, verifying the bill, multiplier, and reward receipt. The standalone entry has no read-only mode: starting it actually spends stamina and claims rewards. Training on the Daily Tasks page is gated by its Read-only preview and is skipped by default. It never chooses a party, buys stamina, or offers the weekly party-page flow. Offline test coverage exists, but it has not been verified end to end on the live game.
- **City Estate Income**: reads the forecast, balance, and cooldown of ordinary income. It only previews by default; after checking the readings, you can enable claiming.
- **Coffee Workshop**: from the open world or main menu, it navigates to the entrance and enters the service screen; if you are already inside, it starts directly. Daily, Fast, and Peak modes automatically prepare drinks, handle minigames, settle, and claim rewards. It never buys or refills stamina.
- **Redvine Card Game**: from the open world or main menu, it navigates to the entrance; if you are already inside, it starts directly and resumes existing progress. It reads your hand and handles plays, discards, in-game shop trades, and settlement. Rewards are skipped by default, so no 5 travel passes are spent, and it never selects "Redvine's End". Play and shop strategies are synced with upstream v1.0.14: multi-step simulated planning, two-play finish planning, and prioritizing upgrades for frequently played hand types.

### Background assistance

- **Combat Assistance**: Auto Battle, Auto Resolve, and Auto Dodge. Enable Simplified Combat and Offensive Assist in the game first. By default, Auto Battle presses middle click once to lock a target in each new fight, then holds left click for combos. The task settings let you change the lock button or turn automatic locking off. ok-spa does not move your character, find paths, or cast active skills.
- **Auto Login**: clicks `CLICK TO START` on the login title screen.
- **Auto Advance Story**: by default clicks advance prompts, or sends Space to advance dialogue when no clickable prompt is available. Turn on "Skip Story" in the task settings to use Skip buttons and confirmations; it is off by default.
- **Auto Collect Clues**: clicks each currently visible clue icon on the collection screen and handles the multiple appearances of a clue according to how many are actually shown. While searching is still active but no clue is visible, it briefly holds `S` to move the camera, waits for the view to settle, and scans again; the lower-right search prompt also serves as a screen check. Once all clues are gone, it clicks "End Observation" automatically, supporting both single-button and "Continue Observing / End Observation" layouts. The interval between consecutive clicks is adjustable in the task settings.

## How it runs

- All tasks target Simplified Chinese game UI and a normally displayed 16:9 game window. They send real foreground mouse and keyboard input through `Pynput` (falling back to `PyDirect`) by default. Keep the game in the foreground while a task is running and do not operate the game mouse or keyboard manually at the same time. Background trigger tasks are on by default; turn off any you do not need on the Tasks page.
- Before sending any input, a task confirms read-only that it has not been stopped, the game window is valid, and the executor is not paused. When the game is actually in the foreground, it also confirms that the user is not holding modifier keys or mouse buttons.
- Claim operations write a local guard file before clicking and clear it only after the screen confirms the result; an unconfirmed claim keeps the record and blocks the next one.
- The app follows the selected interface language. With Simplified Chinese selected, task names, setting labels and options, validation errors, task results, and run notifications are shown in Chinese. Internal config values, logs, and saved reports remain in English to stay compatible with existing configurations and make troubleshooting easier.
- Screenshot templates are matched with the original template and threshold first. Only when that direct match fails does recognition retry with grayscale contour matching that tolerates darker, brighter, or slightly scaled renders. Templates, click positions, and task trigger conditions are unchanged.

Task icons, settings search, notification credential masking, and template groups are described under [Settings and Configuration](https://yibotvt.github.io/en/docs/configuration/) on the official website.

## Download and get started

> **Installing this fork (ok-spa-global)?** Follow the step-by-step guide in [README.md](README.md#download-and-get-started) instead: install the official ok-spa, then copy this repository over its code folder.

1. Download the latest Windows installer or full archive from [Releases](https://github.com/yiboTvT/ok-spa/releases/latest).
2. Run the installer, or extract the full archive completely to a writable folder before launching. Release packages include the required Python runtime and dependencies.
3. Launch and log in to the game, then open ok-spa. Opening the app neither starts the game nor takes over the foreground.
4. Follow [Quick Start](https://yibotvt.github.io/en/docs/getting-started/) on the official website to check your settings and run your first task.

For your first run, take a few minutes to read [Tasks at a Glance](https://yibotvt.github.io/en/docs/tasks/) and learn where each task starts, what it does, and which features claim rewards or spend resources.

## Official website and documentation

The [official website](https://yibotvt.github.io/en/) hosts the complete documentation in Chinese and English. Common entry points:

- [Official website](https://yibotvt.github.io/en/): project overview and documentation home
- [Quick Start](https://yibotvt.github.io/en/docs/getting-started/): installation, first run, pausing, and stopping
- [Settings and Configuration](https://yibotvt.github.io/en/docs/configuration/): game path, display and input, template groups, and updates
- [Tasks at a Glance](https://yibotvt.github.io/en/docs/tasks/): every task and its default behavior
- [FAQ](https://yibotvt.github.io/en/docs/faq/): common questions, risk notes, and how to report feedback
- Task guides: [Daily Tasks and Auto Training](https://yibotvt.github.io/en/docs/daily/) · [City Estate Income](https://yibotvt.github.io/en/docs/estate/) · [Coffee Workshop](https://yibotvt.github.io/en/docs/coffee/) · [Redvine Card Game](https://yibotvt.github.io/en/docs/cardgame/)
- [Development and Release](https://yibotvt.github.io/en/docs/development/): running from source, testing, template adaptation, MCP debugging, and releases

Chinese documentation is available on the official website at [简体中文](https://yibotvt.github.io/). Sources live under [`docs/`](docs/).

## Feedback

Found a problem or have a feature suggestion? Reach us through [GitHub Issues](https://github.com/yiboTvT/ok-spa/issues) or the [QQ group 230128311](https://qm.qq.com/q/gkZUCKG3x6). When reporting a problem, include the ok-spa version, Windows version, game resolution, task name, and steps to reproduce, along with the relevant logs from `logs/`. Mask UIDs, character names, and personal paths in screenshots.

## Automatic updates

Standalone release packages support in-app updates. When the release provides an incremental patch matching the installed version, the client downloads `*-patch-*.zip` first and replaces only changed files. If no patch matches or verification fails, it falls back to ranged or full updates automatically. `ok-oldking/pyappify` verifies and applies the packages; running from source never self-updates.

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

- [ok-script](https://github.com/ok-oldking/ok-script): automation framework and task runtime.
- [ok-script-app](https://github.com/ok-oldking/ok-script-app): project template and desktop app foundation.
- [OnnxOCR](https://github.com/ok-oldking/OnnxOCR): text recognition support.
- [PyQt-Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets): interface controls and themes.
- [silverpalace-auto](https://github.com/Gloaming02/silverpalace-auto): reference logic, strategies, and assets for Coffee Workshop and Redvine Card Game, MIT licensed.
- [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp): reference open-world/main-menu activity navigation rules and 51 navigation templates at 1920×1080 for Coffee Workshop and Redvine Card Game.

Third-party sources, original licenses, and rights information for game artwork are under [`third_party/`](third_party/) and [`icons/README.md`](icons/README.md). App icons and game artwork are not covered by this project's AGPL license.
