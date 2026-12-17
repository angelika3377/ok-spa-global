<img src="icons/icon.png" width="148" alt="ok-spa icon">

# ok-spa-global

**English Translation for Global use**

This fork of [yiboTvT/ok-spa](https://github.com/yiboTvT/ok-spa) focuses on English localization for global users. Localization is a work in progress. English application text does not yet imply compatibility with the English in-game interface. Existing OCR rules and automation behavior are preserved.


**A Windows desktop automation assistant for *Silver Palace***

[English documentation](https://yibotvt.github.io/ok-spa/en/) · [简体中文](README_zh.md) · [Upstream release](https://github.com/yiboTvT/ok-spa/releases/latest)

ok-spa turns repetitive in-game actions into tasks you can pause and stop at any time. It runs locally, recognizes what is on the screen, and operates the game with mouse and keyboard input.

> **Before you start:** Automation tools may violate the game's terms of service and lead to account penalties. Some tasks claim rewards or spend in-game resources, so review their settings first. The project is still in active development and has not been tested over long live sessions for every feature. Start with a read-only preview or a feature that is off by default.

## Features

**Daily activities and resources**

- **Daily Automation**: runs the integrated daily modules from the game's main screen; currently only ordinary City Estate income. It previews without claiming by default and saves a report for each run.
- **City Estate Income**: reads the forecast, balance, and cooldown of ordinary income. It only previews by default; after checking the readings, you can enable claiming.
- **Coffee Workshop**: start it inside the service screen. Daily, Fast, and Peak modes automatically prepare drinks, handle minigames, settle, and claim rewards. It never buys or refills stamina.
- **Redvine Card Game**: start it inside the activity screen. It reads your hand and handles plays, discards, in-game shop trades, and settlement. Rewards are skipped by default, so no 5 travel passes are spent, and it never selects "Redvine's End".

**Background assistance**

- **Combat Assistance**: Auto Battle, Auto Resolve, and Auto Dodge. Enable Simplified Combat and Offensive Assist in the game first. ok-spa does not move your character, find paths, select targets, or cast active skills.
- **Auto Login**: clicks `CLICK TO START` on the login title screen.
- **Auto Skip Story**: recognizes and confirms the skip prompt. When enabled, it skips story scenes it encounters.
- **Auto Collect Clues**: clicks each currently visible clue icon on the collection screen. The same clue may have several appearances, and there may be 1–5 or more in a scene. The task handles as many as are visible.

All tasks target Simplified Chinese game UI and a visible 16:9 game window in the foreground. Background trigger tasks are enabled by default; turn off any you do not need on the Tasks page.

## Download and get started

1. Download the latest Windows installer or full archive from [Releases](https://github.com/yiboTvT/ok-spa/releases/latest).
2. Run the installer, or extract the full archive completely to a writable folder before launching. Release packages include the required Python runtime and dependencies.
3. Launch and log in to the game, then open ok-spa. Opening the app neither starts the game nor takes over the foreground.
4. Follow [Quick Start](https://yibotvt.github.io/ok-spa/en/getting-started/) to check your settings and run your first task.

Take a few minutes to read [Tasks at a Glance](https://yibotvt.github.io/ok-spa/en/tasks/) to learn where each task starts, what it does, and which features claim rewards or spend resources.

## Documentation

- [Quick Start](https://yibotvt.github.io/ok-spa/en/getting-started/): installation, first run, pausing, and stopping
- [Settings and Configuration](https://yibotvt.github.io/ok-spa/en/configuration/): game path, display and input, template groups, and updates
- [Tasks at a Glance](https://yibotvt.github.io/ok-spa/en/tasks/): every task and its default behavior
- Task guides: [Daily Automation](https://yibotvt.github.io/ok-spa/en/daily/) · [City Estate Income](https://yibotvt.github.io/ok-spa/en/estate/) · [Coffee Workshop](https://yibotvt.github.io/ok-spa/en/coffee/) · [Redvine Card Game](https://yibotvt.github.io/ok-spa/en/cardgame/)
- [Development and Release](https://yibotvt.github.io/ok-spa/en/development/): running from source, testing, template adaptation, MCP debugging, and releases

Chinese documentation is available at [简体中文](https://yibotvt.github.io/ok-spa/). Sources live under [`docs/`](docs/).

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

`tools/check.py` runs these checks together. See [Development and Release](docs/development.md) and [`AGENTS.md`](AGENTS.md) for details.

## License and credits

ok-spa is licensed under the **GNU Affero General Public License v3.0 or later**. See [`LICENSE`](LICENSE).

Thanks to the projects and contributors that made this possible:

- [ok-script](https://github.com/ok-oldking/ok-script): automation framework and task runtime.
- [ok-script-app](https://github.com/ok-oldking/ok-script-app): project template and desktop app foundation.
- [OnnxOCR](https://github.com/ok-oldking/OnnxOCR): text recognition support.
- [PyQt-Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets): interface controls and themes.
- [silverpalace-auto](https://github.com/Gloaming02/silverpalace-auto): reference logic, strategies, and assets for Coffee Workshop and Redvine Card Game, MIT licensed.
- [SilverPalaceQuickLaunch](https://github.com/WGecy/SilverPalaceQuickLaunch): reference implementation for the quick-launch handshake, MIT licensed.

Third-party sources, original licenses, and rights information for game artwork are under [`third_party/`](third_party/) and [`icons/README.md`](icons/README.md). App icons and game artwork are not covered by this project's AGPL license.
