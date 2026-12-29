<p align="center">
  <img src="icons/icon.png" width="148" height="148" alt="ok-spa icon">
</p>
<h1 align="center">ok-spa-global</h1>

<p align="center"><strong>English translation and English-client support for <em>Silver Palace</em> (Global)</strong></p>

<p align="center">
  <a href="README_en.md">Upstream README (English)</a> · <a href="README_zh.md">简体中文</a> ·
  <a href="https://yibotvt.github.io/en/">Official website</a> ·
  <a href="https://github.com/angelika3377/ok-spa-global/releases/latest"><strong>Download ok-spa-global</strong></a>
</p>

This fork of [yiboTvT/ok-spa](https://github.com/yiboTvT/ok-spa) adds English localization for global users and adapts the parts that can already work with the **English in-game interface**. Everything else follows upstream: most tasks still recognize Simplified Chinese game text, so see the next section for what works on an English client.

## Features

### Daily activities and resources

- **Daily Tasks**: run twelve independently switchable steps in your chosen order from the dedicated **Daily Tasks** sidebar page (drag the handles to reorder): Auto Training (off by default), ordinary City Estate income, plus the free rewards on 城中漫游, 侦探行令, and 阶段计划 (ported from ok-sp). It previews read-only by default and saves a report for every run. To include training, switch off Read Only and choose a dungeon; otherwise the page explains what is missing and will not start. The optional OCR sign-in and mail claim-all sections are off by default pending live calibration. A failed step is reported and the next one still runs. Only a gauntlet that is still open ends the run. Nothing is stored between runs: if a claim was not confirmed, check it in the game before running again.
- **Background play (Child Session)**: the game can run in a separate Windows session, so your own mouse and keyboard stay free. Setup needs administrator rights and your Windows password once; see [Settings and Configuration](docs/en/configuration.md). The automatic start also recognizes the English launcher (**Start Game**). For manual control, use **Expand preview** and turn off **View only**.
- **Auto Redeem Codes**: enters gift codes in the game settings. Simplified Chinese UI only.
- **Auto Training**: the separate manual task entry and its own settings are retained, and the same feature is also the seventh step on the Daily Tasks page. After picking a dungeon category and an ordinary dungeon (the default `暂未选择` does not run), it navigates to the dungeon, takes the highest unlocked difficulty, and runs until stamina runs out, for a fixed completed-round target, or according to the configured claim multiplier, verifying the bill, multiplier, and reward receipt. The standalone entry has no read-only mode: starting it actually spends stamina and claims rewards. Training on the Daily Tasks page is gated by its Read-only preview and is skipped by default. It never chooses a party, buys stamina, or offers the weekly party-page flow. Offline test coverage exists, but it has not been verified end to end on the live game.
- **City Estate Income**: reads the forecast, balance, and cooldown of ordinary income. It only previews by default; after checking the readings, you can enable claiming. With claiming on, it also collects finished assistance: it opens the report and presses Quick Assist, which sends the same characters out again.
- **Coffee Workshop**: from the open world or main menu, it navigates to the entrance and enters the service screen; if you are already inside, it starts directly. Daily, Fast, and Peak modes automatically prepare drinks, handle minigames, settle, and claim rewards. It never buys or refills stamina. This original task reads the Simplified Chinese UI only and is not in the task list of this fork; use the two **EN** coffee tasks.
- **Redvine Card Game**: from the open world or main menu, it navigates to the entrance; if you are already inside, it starts directly and resumes existing progress. It reads your hand and handles plays, discards, in-game shop trades, and settlement. Rewards are skipped by default, so no 5 travel passes are spent, and it never selects "Redvine's End". Play and shop strategies are synced with upstream v1.0.14: multi-step simulated planning, two-play finish planning, and prioritizing upgrades for frequently played hand types.

### Background assistance

- **Combat Assistance**: Auto Battle, Auto Resolve, Auto Dodge, Auto Skill Dial (times `E` on Cynthia II's dial), and Auto F Prompts (finisher ring and quick-time discs). Enable Simplified Combat and Offensive Assist in the game first. By default, Auto Battle presses middle click once to lock a target in each new fight, then holds left click for combos and uses `E` and `Q` when their icons light up. The task settings let you change the lock button or turn automatic locking off. ok-spa does not move your character, find paths, or switch characters.
- **Auto Login**: clicks `CLICK TO START` on the login title screen.
- **Auto Advance Story**: by default clicks advance prompts, or sends Space to advance dialogue when no clickable prompt is available. Turn on "Skip Story" in the task settings to use Skip buttons and confirmations; it is off by default. When a dialogue offers exactly one answer, it presses F to choose it.
- **Auto Collect Clues**: clicks each currently visible clue icon on the collection screen and handles the multiple appearances of a clue according to how many are actually shown. While searching is still active but no clue is visible, it briefly holds `S` to move the camera, waits for the view to settle, and scans again; the lower-right search prompt also serves as a screen check. Once all clues are gone, it clicks "End Observation" automatically, supporting both single-button and "Continue Observing / End Observation" layouts. The interval between consecutive clicks is adjustable in the task settings.

## English (Global) client support

What this fork changes so that features work with the English game interface:

- **Combat Assistance**: combat is recognized from the text-free HP bar end cap and the icon column of the right-hand legend (Casual Mode / Lock-On / Parry / Dodge), so Auto Battle no longer needs the Chinese legend. Parry and Dodge prompts are also recognized by their icon alone.
- **Daily Gauntlet (English OCR)**: the **Auto Training** step of the Daily Tasks run can train in any Daily Routine, Potential Exploration, Implement Overhaul or Method Mastery gauntlet (not the weekly Case Review): Fast Travel (or Go, after which you walk to the entrance yourself), `F` → Start Gauntlet → Enter Gauntlet, fight with Auto Battle, walk to the reward (if it is not reached in 90 seconds, the run waits for you to walk there; you may also press `F` or claim yourself, and the Vitality you spend counts towards the goal), `F` → Claim Rewards with the x2/x1 multiplier, then Try Again until the Vitality goal is reached and Exit Gauntlet. It reads English text (`Claim Rewards`, `Spend Vitality now?`, `Gauntlet Complete`, `Try Again`, `Exit Gauntlet`, `Cost: 30`). Pick the gauntlet and mode on the **Daily Tasks** page: click the Auto Training step. With that step off, no Vitality is spent. Set `Vitality Goal`, `Loading Timeout (s)` (default 180) and `Battle Timeout (s)` in `configs/AutoDailyTask.json`. It never refills Vitality.
- **City Estate**: an extra read of the income counter, and a fallback that skips the claim instead of blocking the whole run when the status stays unreadable.
- **Sign-in and mail**: the daily sign-ins in City Events (Opening Sign In and both weeks of Fortnight of Deduction) and Claim All in the mailbox. Claim All is clicked only when a mail shows a red dot; Delete Read is never clicked.
- **Partner gifts**: an optional Daily Tasks step that gives gifts from your bag to the partners you choose, within the daily limits. It never buys anything. Built from guide screenshots of the English client and not yet tried live; see [Partner gifts](docs/en/daily.md#partner-gifts).
- **Hilbert's Hotel (EN)**: plays a stay: fights, reward cards, random events and doors, up to the last room. Buying, spending Vitality and checking out are separate options, all off by default. Choose a level under **Check In** to let it go to the hotel and check in as well. It can also repeat a lost stay and claim the free weekly rewards after checking out (all three not yet tested in the live game).
- **Coffeehouse - Peak Service (EN)** and **Gift Guide**: see [Hotel, Peak Service and Gift Guide](docs/en/bureau.md).
- **Scarlet Gambit (Redvine Card Game, first part)**: plays and discards at the table of the English client, started from the character page or the table. In the shop between rounds it buys Lagers and Informants with in-match currency, like on the Chinese client, but only cards whose English effect text it knows. With all slots full it can sell a weaker Informant for a clearly stronger offer, and it buys and uses the Wax Seals whose effect it knows; both options are on by default and not yet tried live. When it does not know the Informants you hold (a match you started yourself), it clicks each one in the shop once and reads its tooltip. It clicks Challenge on the character page and Begin on the difficulty page, and at the end Exit instead of Try Again, so the next level follows (it stops after the same level was lost 5 times). With Claim Rewards on it first claims the chests (5 Free Time each; 30 to 40 in total so far, depending on the level). Other pages are not known in English yet: the task clicks nothing there, saves a local screenshot, and goes on when you reach the next round yourself (it stops after 3 minutes).
- **Global activities (experimental)**. Open Detective’s Gauntlets for Weekly Boss. Starting with your current party and claiming the reward for 60 Vitality are separate options, both off by default; the claim is sent once, only when the page shows this price, and never refills. Training Target previews the first supported activity next to a missing amount. A single 30 Vitality run requires explicit opt-in. Start Auto Bounty from an open case. Auto Map Fast Travel is off by default and watches an opened map panel. Auto Login checks for Luna’s Grace after a login click.
- **Redemption codes** use the [GamesRadar Global guide](https://www.gamesradar.com/games/action-rpg/silver-palace-codes/) with a built-in fallback. Check mail for delivery.
- **Credits**. The bounty, map and gacha modules adapt [yiboTvT/ok-spa](https://github.com/yiboTvT/ok-spa) (b5ad36f). Thanks to the upstream contributors and to [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp) for the dialogue and clue work.
- **Gacha Analysis (sidebar page)**: pull history, pity counters, luck rating and a drop forecast, in English. **Refresh** reads the login that the game saved on this PC and asks only the official Global login and pull history services; the login is never saved or logged, and a redirect to any other host stops the sync. Records stay in `reports/gacha/`. Character pictures come from public community sources, without any account data; turn them off with **Display > Allow online character artwork**. Not yet tested with a live account. See [Gacha Analysis](docs/en/gacha.md).
- **Interrupted claims**: after an interrupted City Roaming or gauntlet claim, the next run checks in the game whether it went through and continues by itself.

The separate **Auto Training** task on the Tasks page uses the same English gauntlet when ok-spa's interface is not Simplified Chinese, with its own dungeon, number of runs and multiplier. If another window comes to the front, a run waits and continues once the game is in front again.

## Royal Equestrian Tournament (EN)

Open Recreational Pursuits or Activity Location, choose one of the four courses in the task settings and run the task. It checks the destination before Fast Travel. It approaches the organizer in up to three short steps and presses F only when the tournament prompt appears. You can also start the task facing the organizer. It presses F again when Take part is selected above Leave. It checks the course at each of the three steps, confirms both course screens and selects Ready with your current rider and mount. The loading timeout defaults to 180 seconds per step. You can also launch the task during a race. Keep the 16:9 game window in front. The experimental driver follows arrows and rails and uses Shift when stamina allows. After one race it dismisses Press anywhere to continue. Claim Rewards (25 Energy) is enabled by default. It checks the cost, balance and 25,000 reward before one claim attempt. It never retries an unconfirmed claim. Not yet tested in a live race.

Steering and race HUD recognition are adapted from [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp). See the [credits](third_party/Xicheng-Z-ok-sp/NOTICE.md).

## How it runs

- All tasks target Simplified Chinese game UI and a normally displayed 16:9 game window. They send real foreground mouse and keyboard input through `Pynput` (falling back to `PyDirect`) by default. Keep the game in the foreground while a task is running and do not operate the game mouse or keyboard manually at the same time. Background trigger tasks are on by default; turn off any you do not need on the Tasks page.
- Before sending any input, a task confirms read-only that it has not been stopped, the game window is valid, and the executor is not paused. When the game is actually in the foreground, it also confirms that the user is not holding modifier keys or mouse buttons.
- The Windows title bar shows whether ok-spa runs as administrator. With ordinary rights, click **Restart as administrator** beside the status and confirm the Windows prompt.
- When the game loses focus, automation pauses and releases held keys and mouse buttons, and continues once the game is in front again. A pause from `F9` or the interface stays until you resume it.
- Claim operations write a local guard file before clicking and clear it only after the screen confirms the result; an unconfirmed claim keeps the record and blocks the next one.
- The app follows the selected interface language. With Simplified Chinese selected, task names, setting labels and options, validation errors, task results, and run notifications are shown in Chinese. Internal config values, logs, and saved reports remain in English to stay compatible with existing configurations and make troubleshooting easier.
- Screenshot templates are matched with the original template and threshold first. Only when that direct match fails does recognition retry with grayscale contour matching that tolerates darker, brighter, or slightly scaled renders. Templates, click positions, and task trigger conditions are unchanged.

- If the captured picture stays black for at least 5 seconds, the app switches to the next capture method by itself. The choice is saved and stays after a restart; you can change it back in the connection settings. See [Screen capture problems](docs/en/configuration.md#screen-capture-problems).
- Saved automatic, click, manual, and MCP screenshots, and images sent by notifications, have the top bar (nickname/currency), UID, and chat areas painted black by default. Template captures, logs, and reports are not masked; check them before sharing.

Task icons, settings search, notification credential masking, and template groups are described under [Settings and Configuration](https://yibotvt.github.io/en/docs/configuration/) on the official website.

## Download and get started

**Just download the latest release and run the installer.** You do not need the official ok-spa, Python, or Git.

1. Open the [latest release](https://github.com/angelika3377/ok-spa-global/releases/latest) and, under **Assets**, download the file ending in **`-http-update.exe`**.
2. Run it and choose a folder of its own, not the folder of the official ok-spa. The installer is not signed, so Windows may show "Windows protected your PC"; choose **More info** → **Run anyway** only if you downloaded it from this page.
3. Log in to the game, then start ok-spa Global.
4. Follow [Quick Start](docs/en/getting-started.md#first-run) to check your settings and run your first task.

| File in the release | What it is for |
| --- | --- |
| `*-setup-*-http-update.exe` | **Recommended installer.** Python and all libraries are included |
| `*-setup-*.exe` (without `http-update`) | The same program, but updates use Git and pip |
| `*-full-*.zip` | Portable version: extract it completely to its own folder and start it from there |
| `*-update.json`, `*-patch-*.zip`, Source code | Not needed for installing |

**Updating:** use **About → App update** in the app. Updates come from this repository.

**Coming from the official ok-spa or a manual installation?** Your settings are not taken over. To keep them, close both programs and copy the old `data\apps\ok-spa\working\configs` folder to `data\apps\ok-spa-global\working\configs` in the new install folder.

<details>
<summary><strong>Advanced: replace the code of the official ok-spa by hand</strong> (not needed if you use the installer)</summary>

You install the official ok-spa, then replace its code with the code from this repository. The official package keeps providing Python and all dependencies.

**Step 1 – install the official ok-spa**

1. Download the latest Windows installer (`*-setup-*.exe`; this guide was written for the one without `-http-update` in its name) from [upstream Releases](https://github.com/yiboTvT/ok-spa/releases/latest) and run it. Choose an install folder you can find again, for example `E:\ok-spa`.
2. Start ok-spa once so it finishes setting up, then close it completely, including the tray icon.

**Step 2 – download this fork**

3. At the top of this repository's GitHub page, click the green **Code** button → **Download ZIP**.
4. Extract the ZIP to a folder **outside** the install folder, for example `E:\ok-spa-global-main`.

**Step 3 – copy the fork over the installed code**

5. The installed app code is in `<install folder>\data\apps\ok-spa\working` (for example `E:\ok-spa\data\apps\ok-spa\working`). It contains `main.py`, `src\`, `assets\`, and `i18n\`.
6. Close ok-spa, open PowerShell, and run these commands with your own two paths in the first two lines:

   ```powershell
   $fork = "E:\ok-spa-global-main"
   $app = "E:\ok-spa\data\apps\ok-spa\working"
   $version = (Select-String -Path "$app\src\config.py" -Pattern '^version = ').Line
   robocopy $fork $app /E /XD .git .github configs logs cache screenshots reports site /XF pyappify.yml
   $config = [IO.File]::ReadAllText("$app\src\config.py") -replace '(?m)^version = "[^"]*"', $version
   [IO.File]::WriteAllText("$app\src\config.py", $config)
   ```

   They copy the fork's files and keep your settings (`configs\`), logs, reports, and the installed version number in `src\config.py`. `pyappify.yml` is skipped because it belongs to the installed launcher. Robocopy reports exit codes 0–7 as success.

   If you installed this fork before with `config.py` skipped, repeat this step: the screenshot mask for nickname and UID is switched on in that file.
7. This version needs newer libraries than ok-spa 0.15.3 and older. Update them once with ok-spa's own Python, again with your own path:

   ```powershell
   Set-Location "E:\ok-spa\data\apps\ok-spa\working"; & "..\python\python.exe" -m pip install -r requirements.txt --no-deps
   ```

**Step 4 – run**

8. Log in to the game, then start ok-spa from its normal shortcut (not from an administrator or sandboxed shell, which cannot capture the screen or send input).
9. Follow [Quick Start](https://yibotvt.github.io/en/docs/getting-started/) to check your settings and run your first task.

**Updating:** download the ZIP again and repeat steps 3–7. **Do not use the in-app updater after this manual installation**: it replaces the `working` folder with official code, and you then have to repeat steps 6 and 7.

</details>

**Privacy:** your settings and screenshots stay on your PC. Put screenshots for local calibration in `tests/fixtures/local/`, which git ignores, and blur your UID before sharing any screenshot.

Take a few minutes to read [Tasks at a Glance](https://yibotvt.github.io/en/docs/tasks/) to learn where each task starts, what it does, and which features claim rewards or spend resources.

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

Found a problem or have a feature suggestion? If the problem also happens with the official ok-spa, report it through [upstream GitHub Issues](https://github.com/yiboTvT/ok-spa/issues) or the [QQ group 230128311](https://qm.qq.com/q/gkZUCKG3x6). When reporting a problem, include the ok-spa version, Windows version, game resolution, task name, and steps to reproduce, along with the relevant logs from `logs/`. Mask UIDs, character names, and personal paths in screenshots.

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
