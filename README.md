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

- **Daily Automation**: runs the integrated daily modules from the game's main screen: ordinary City Estate income, plus the free rewards on 城中漫游, 侦探行令, and 阶段计划 (ported from ok-sp). Optional OCR sign-in and mail claim-all sections are off by default pending live calibration and share the fail-closed claim guard. It previews without claiming by default; the reward master switch and each section have their own switch so you can run only the parts you choose, and it saves a report for each run.
- **City Estate Income**: reads the forecast, balance, and cooldown of ordinary income. It only previews by default; after checking the readings, you can enable claiming.
- **Coffee Workshop**: from the open world or main menu, it navigates to the entrance and enters the service screen; if you are already inside, it starts directly. Daily, Fast, and Peak modes automatically prepare drinks, handle minigames, settle, and claim rewards. It never buys or refills stamina.
- **Redvine Card Game**: from the open world or main menu, it navigates to the entrance; if you are already inside, it starts directly and resumes existing progress. It reads your hand and handles plays, discards, in-game shop trades, and settlement. Rewards are skipped by default, so no 5 travel passes are spent, and it never selects "Redvine's End". Play and shop strategies are synced with upstream v1.0.14: multi-step simulated planning, two-play finish planning, and prioritizing upgrades for frequently played hand types.

**Background assistance**

- **Combat Assistance**: Auto Battle, Auto Resolve, and Auto Dodge. Enable Simplified Combat and Offensive Assist in the game first. By default, Auto Battle presses middle click once to lock a target in each new fight, then holds left click for combos. The task settings let you change the lock button or turn automatic locking off. ok-spa does not move your character, find paths, or cast active skills.
- **Auto Login**: clicks `CLICK TO START` on the login title screen.
- **Auto Advance Story**: by default clicks advance prompts, or sends Space to advance dialogue when no clickable prompt is available. Turn on "Skip Story" in the task settings to use Skip buttons and confirmations; it is off by default.
- **Auto Collect Clues**: clicks each currently visible clue icon on the collection screen. The same clue may have several appearances, and there may be 1–5 or more in a scene. A task setting controls the interval between consecutive clue clicks. The task handles as many as are visible, then clicks "End Observation" at the lower right once all clues are gone.

All tasks target Simplified Chinese game UI and a visible 16:9 game window in the foreground. Background trigger tasks are enabled by default; turn off any you do not need on the Tasks page.

Before sending any input, a task confirms read-only that it has not been stopped, the game is still in the foreground, and the user is not holding modifier keys or mouse buttons. Claim operations write a local guard file before clicking and clear it only after the screen confirms the result; an unconfirmed claim keeps the record and blocks the next one.

The app follows the selected interface language. With Simplified Chinese selected, task names, setting labels and options, validation errors, task results, and run notifications are shown in Chinese. Internal config values, logs, and saved reports remain in English to stay compatible with existing configurations and make troubleshooting easier.

Screenshot templates are matched with the original template and threshold first. Only when that direct match fails does recognition retry with grayscale contour matching that tolerates darker, brighter, or slightly scaled renders. Templates, click positions, and task trigger conditions are unchanged.

## Download and get started

1. Download the latest Windows installer or full archive from [Releases](https://github.com/yiboTvT/ok-spa/releases/latest).
2. Run the installer, or extract the full archive completely to a writable folder before launching. Release packages include the required Python runtime and dependencies.
3. Launch and log in to the game, then open ok-spa. Opening the app neither starts the game nor takes over the foreground.
4. Follow [Quick Start](https://yibotvt.github.io/ok-spa/en/getting-started/) to check your settings and run your first task.

Take a few minutes to read [Tasks at a Glance](https://yibotvt.github.io/ok-spa/en/tasks/) to learn where each task starts, what it does, and which features claim rewards or spend resources.

## Using this fork's code with the official installer

This fork has no installer of its own. You install the official ok-spa release, then replace its code with the code from this repository. The official package keeps providing the bundled Python runtime and dependencies.

1. **Install the official release** from [upstream Releases](https://github.com/yiboTvT/ok-spa/releases/latest), as described above, and start it once so it finishes setting up. Then close ok-spa completely, including the tray icon.
2. **Find the app code folder.** It is inside the install folder: `<install folder>\data\apps\ok-spa\working` (for example `E:\ok-spa\data\apps\ok-spa\working`). It contains `main.py`, `src\`, `assets\`, and `i18n\`.
3. **Get this fork's code**: on this repository's GitHub page choose **Code → Download ZIP** and extract it, or `git clone` the repository to any folder outside the install folder.
4. **Copy the fork over the app code**, keeping your own settings, logs and reports. In PowerShell, with your own paths:

   ```powershell
   robocopy "<fork folder>" "<install folder>\data\apps\ok-spa\working" /E /XD .git .github configs logs cache screenshots reports site /XF config.py
   ```

   `configs\` holds your task settings and claim guards, so it is never overwritten. `src\config.py` is excluded because it carries the installed version number used by the updater. If a release ever adds new task registrations to it, copy that file too.
5. **Start ok-spa** from its normal shortcut, so it runs as your user. Screen capture and input do not work from a low-privilege shell. The new code is loaded at startup.

To update later, download the fork again and repeat step 4. **Do not use the in-app updater** while you run this fork's code: an official update replaces the `working` folder with upstream code, and you have to repeat step 4 afterwards. If the fork's `requirements.txt` ever needs packages the installed release does not have, install the matching official release first.

Personal data stays on your PC. Screenshots used for local calibration belong in `tests/fixtures/local/`, which git ignores. Blur your UID before sharing any screenshot.

## Documentation

- [Quick Start](https://yibotvt.github.io/ok-spa/en/getting-started/): installation, first run, pausing, and stopping
- [Settings and Configuration](https://yibotvt.github.io/ok-spa/en/configuration/): game path, display and input, template groups, and updates
- [Tasks at a Glance](https://yibotvt.github.io/ok-spa/en/tasks/): every task and its default behavior
- Task guides: [Daily Automation](https://yibotvt.github.io/ok-spa/en/daily/) · [City Estate Income](https://yibotvt.github.io/ok-spa/en/estate/) · [Coffee Workshop](https://yibotvt.github.io/ok-spa/en/coffee/) · [Redvine Card Game](https://yibotvt.github.io/ok-spa/en/cardgame/)
- [Development and Release](https://yibotvt.github.io/ok-spa/en/development/): running from source, testing, template adaptation, MCP debugging, and releases

Chinese documentation is available at [简体中文](https://yibotvt.github.io/ok-spa/). Sources live under [`docs/`](docs/).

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

`tools/check.py` runs these checks together. See [Development and Release](docs/development.md) and [`AGENTS.md`](AGENTS.md) for details.

## License and credits

ok-spa is licensed under the **GNU Affero General Public License v3.0 or later**. See [`LICENSE`](LICENSE).

Thanks to the projects and contributors that made this possible:

- [ok-script](https://github.com/ok-oldking/ok-script): automation framework and task runtime.
- [ok-script-app](https://github.com/ok-oldking/ok-script-app): project template and desktop app foundation.
- [OnnxOCR](https://github.com/ok-oldking/OnnxOCR): text recognition support.
- [PyQt-Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets): interface controls and themes.
- [silverpalace-auto](https://github.com/Gloaming02/silverpalace-auto): reference logic, strategies, and assets for Coffee Workshop and Redvine Card Game, MIT licensed.
- [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp): reference open-world/main-menu activity navigation rules and 51 navigation templates at 1920×1080 for Coffee Workshop and Redvine Card Game.
- [SilverPalaceQuickLaunch](https://github.com/WGecy/SilverPalaceQuickLaunch): reference implementation for the quick-launch handshake, MIT licensed.

Third-party sources, original licenses, and rights information for game artwork are under [`third_party/`](third_party/) and [`icons/README.md`](icons/README.md). App icons and game artwork are not covered by this project's AGPL license.
