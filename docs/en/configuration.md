# Settings and Configuration

Most options can be changed on the Settings and Tasks pages in ok-spa. There is no need to edit configuration files by hand; changes are saved under `configs/` in the app directory.

## Shortcuts

| Action | Default shortcut |
| --- | --- |
| Start, pause, or resume execution | `F9` |
| Stop execution and clear one-time tasks in the queue | `Ctrl+Alt+F8` |

Pressing `F9` to start, pause, resume, or cancel a launch also shows a system tray notification stating whether ok-spa is **On** or **Off**. Clicking the run button in the window does not send this notification. No tray notification appears when system tray notifications are turned off in the notification settings.

Background trigger tasks each have their own switch. Once turned off, a trigger stays off and does not turn back on just because the executor is still running.

## Game Launch and Path {#game-launch-and-path}

Open **Settings → Game Launch** to adjust how the game is started.

### Game Path

If the official launcher cannot be detected automatically, enter the official launcher (`Launcher.exe`), the launcher installation folder, or the game folder here.

### Launching the game

When you start the game explicitly or run a manual task that needs the game, ok-spa opens the official launcher (or reuses its window if it is already open). If the launcher's main button offers an update action such as **更新**, **立即更新**, or **继续更新**, the app clicks it automatically and waits for downloading, verification, extraction, and installation to finish while keeping the startup progress visible. If an update is paused and the launcher offers a continue button, the app resumes it automatically. Once the main button becomes **开始游戏**, ok-spa clicks it and continues with the normal wait for the game window. If the update fails or does not finish for a long time, or the launcher requires a login or shows **游戏运行中** without a detectable game window, the app shows a message asking you to handle it in the official launcher first. Clicking the cancel button in the top-right corner while starting or waiting for an update stops the wait and leaves the starting state immediately; it does not close an already opened official launcher or a running game. If the game is already running but its window is minimized or in the background, the app restores and foregrounds the existing window instead of starting a second copy. If a stale game process is still alive without a real game window, the app ignores its hidden helper windows instead of getting stuck on them and opens the official launcher to continue.

### Resume when the game window is ready

This option is on by default. When the app first sees a usable game window, or the game returns after being minimized or moved offscreen, the executor resumes automatically if it was paused. This only resumes execution; it does not start the game.

Opening ok-spa or toggling the main switch in the top-right corner never starts the game or brings its window forward. The game is brought to the foreground only after a manual task has started and is ready to run.

## Display and input

### Resolution and aspect ratio

Task templates are calibrated mainly for **16:9**. A common resolution such as 1920×1080 is recommended, with a minimum client resolution of 1280×720.

16:10 is kept only for legacy templates and is not fully supported by every task. Other aspect ratios, windowed mode that changes the ratio, cropping, and scaling can all cause recognition failures. Only Simplified Chinese game UI is supported.

### Foreground operation and mouse/keyboard input

ok-spa reads task progress from screen recognition and uses real foreground mouse and keyboard input through `Pynput` (falling back to `PyDirect`) by default. Testing showed that `PostMessage` can send only some keyboard messages and ordinary clicks, cannot switch Auto Training's category tabs, and breaks Auto Battle, so it is no longer the default interaction method.

- Keep the game window displayed normally and in the foreground while a task runs; do not minimize or cover it with other windows, and do not operate the game mouse or keyboard manually at the same time.
- Auto Battle, Auto Resolve and Auto Dodge require real foreground input; they wait or pause actions when the game is not in the foreground.
- Do not run the app or game in a low-privilege child process, Windows Sandbox, or a session without an interactive desktop. Screen capture or input may not work there.
- If frames stop updating, first check whether the game is minimized, fully covered by another window, or running with insufficient permissions.

Auto Battle, Auto Resolve, and Auto Dodge also require the matching assistance options enabled in the game. See [Combat Assistance](tasks.md#combat-assistance).

### Screen capture problems

ok-spa automatically checks the screen-capture methods supported by the system at startup; manual configuration is usually unnecessary. If frames stop updating or tasks cannot recognize the screen, first make sure the game window is displayed normally, not minimized or fully covered, and running in a normal interactive Windows desktop session. When reporting a problem, include your Windows version, game window mode, and the capture information from the log.

See [Development and Release](development.md#screen-capture-compatibility) for screen-capture backend and compatibility details.

## Administrator mode

A pill in the middle of the title bar shows the current Windows privilege level of ok-spa. Green **Administrator mode** means the app is running as administrator. Orange **Not running as administrator** means it has ordinary rights, and a **Restart as administrator** button is shown beside the status.

Choosing **Restart as administrator** opens the Windows User Account Control (UAC) confirmation. After approval, ok-spa starts a new elevated instance and automatically closes the old window. Cancelling UAC leaves the current instance running and makes the button available again. If Windows cannot start the elevated process, the current window stays open and a notification shows the error code and what to do next. This action restarts ok-spa only and does not close the game.

## Interface and task icons

When the interface language is Simplified Chinese, the Settings page and the headings, groups, buttons, field help, and dropdown choices on Basic Options, Game Launch, App Launcher, and Notification are also shown in Chinese. Configuration keys, stored values, and logs remain in English, so existing configurations need no migration.

A search field at the top of the Settings page filters sections as you type. All entered keywords must match, and the search checks headings, field help, buttons, and dropdown choices. A message appears when nothing matches; clearing the field restores every section and returns to the top.

Credential fields such as notification API tokens, passwords, secrets, and webhook URLs are masked with dots by default so they are not exposed in screenshots or demos. Use the eye button beside the field to reveal them temporarily or hide them again; the stored value is unchanged. Ordinary server hosts, chat IDs, and other non-credential fields remain visible.

Each built-in task has its own line icon, using the same theme palette in the task list and the task detail header. Tile fill, outline, and artwork adapt automatically when you switch between light and dark themes. Custom tasks without artwork keep their initials. Icons always keep their regular theme colors and full contrast; they never turn gray or change color when a task is disabled, waiting, running, or paused, and they carry no badge or dot. Icons identify tasks; the existing status labels, switches, and action buttons communicate state.

Collapsible trigger groups such as Combat Assist use the same fine-line chevrons as the rest of the app. The chevron flips when the group is expanded or collapsed, and hovering uses the standard control background.

Task settings and grouped settings sections show Reset only after their values differ from the defaults. Resetting first explains what will be lost and asks for confirmation.

## Notification channels

The Notification page groups delivery providers into separate cards: system tray, Bark, Discord, Telegram, WeCom, QQ Bot, PushPlus, SMTP email, and the unstable QQ / WeChat desktop clients. Each channel keeps its own master switch, and its detail fields appear only after it is enabled. Grouping changes only the presentation; configuration keys and delivery behavior stay the same.

## Screenshot and notification privacy mask

The **Screenshot Privacy** section on the Settings page controls images saved or sent outside the game-recognition path. `Mask Private Info in Screenshots` is on by default; when enabled, it covers only the bottom-left UID area with solid black, with no other region options. Masking never changes the original frame used for game recognition.

- Covered: automatic screenshots saved by ok-script, click screenshots, manual captures, MCP screenshots, and copies of images sent by task notifications to configured channels. Changes take effect on the next save or send without a restart.
- Not covered: the original live recognition frame in memory, template images and annotations produced by template capture, run logs, event logs, JSON reports, and screenshots you save separately with other tools. Do not disable protection to capture recognition templates and then publish the unmasked templates or originals in a public issue.
- With the master switch off, newly saved or sent images remain unmasked. Missing settings or an invalid switch value conservatively fall back to masking on; if you deliberately turned the master switch off, it is not turned back on automatically.
- The offline screenshot diagnosis tool has its own mask arguments (it paints only the `uid` region black by default, and also accepts custom relative rectangles on the command line) and is separate from this global setting; see [Development and Release](development.md#offline-screenshot-diagnosis).

The UID box is calibrated from real 16:9 captures and covers only the bottom-left UID text with a small margin; unusual resolutions, custom layouts, or cropped images can still contain other private information. Review screenshots, logs, and reports manually before posting them, and do not rely on automatic masking alone.

## Templates and groups

The Templates page organizes screenshots by the UI they represent. A group bar at the top helps manage multiple samples:

- **Create a group**: enter a name to create it and switch to it automatically. New screenshots are assigned to the active group.
- **Rename a group**: changes only the group name, not the templates inside it.
- **Move templates in or out**: select templates and use the group controls to assign them to the current group or return them to ungrouped.
- **Delete a group**: only removes the group assignment. Template images and recognition data are not deleted.

The group filter and the create, rename, delete, and move actions share the page-title row. The four management actions are icon buttons whose names and purposes appear on hover. When the window narrows, the search field contracts first to leave room for the group controls. Template search works together with the current group filter, making it easier to find a particular sample among several similar captures. Templates and groups are stored under `ok_templates/`.

## Updates

When installing from Releases, use the setup whose filename includes `-http-update`. It fetches runtime dependencies and package updates over HTTP and does not require Git on your computer; the original setup installer still uses a Git source. The two installers have different shortcuts and uninstall entries, so install them in separate folders and do not overwrite one with the other. The full ZIP remains a portable archive. Source checkouts never apply these package updates.

Use **About → App update** to check for and download a new version. The MirrorChyan CD-KEY field, its Save and Buy buttons, and **Custom GitHub mirror (optional)** are all in this section; there is no separate update-source section. The route is automatic: a saved MirrorChyan CD-KEY (or one supplied through the environment) prefers MirrorChyan and falls back to GitHub on failure. Without a CD-KEY, updates use GitHub directly and never try MirrorChyan. Only standalone release packages can download and apply release packages; a source checkout never updates itself.

In a source checkout, **About → App update** exposes the same automatic update routing, MirrorChyan CD-KEY validation, and version check as a release package, so developers can reproduce reported problems. Only inspection and settings are shared: actual source upgrades still use the checkout's Git update flow and never download or apply release-package ZIPs. Source runs store the CD-KEY separately in `configs/dev_update_source.json` without changing release-package settings and also honor the `PYAPPIFY_MIRRORCHYAN_CDK` environment variable; the old `PYAPPIFY_UPDATE_SOURCE` variable and saved manual source choice no longer apply. The CD-KEY is used only for local validation and downloads, so never commit or share that file.

The CD-KEY field and its Save and Buy buttons remain visible whichever route is active, so you can enter or replace a CD-KEY at any time. Whether a CD-KEY exists determines the route automatically; there is no manual source switch.

When the release provides an incremental patch matching the installed version, the app downloads that patch first and replaces only added or changed files. Files removed by the new version are cleaned up automatically; user configuration and logs are left untouched. If no patch matches, the patch fails verification, or it is not smaller than the full archive, the updater falls back to ranged or full downloads automatically.

If downloads from GitHub are slow, open **Custom GitHub mirror (optional)** and enter either a mirror prefix such as `https://gh-proxy.com/` or a full URL template containing `{url}`. Leave it blank to connect to GitHub directly. Without a CD-KEY, updates use GitHub through the custom mirror when configured, or connect directly otherwise. With a CD-KEY, MirrorChyan is preferred and GitHub is the fallback route. The mirror applies only to GitHub downloads, not MirrorChyan. GitHub version checks still contact `api.github.com`; use only mirrors you trust. When a saved CD-KEY selects MirrorChyan, checking a version uses an endpoint that carries no CD-KEY and does not use any of its daily downloads. Release notes come from MirrorChyan as returned; that endpoint may return only a placeholder.

## Error screenshots and log export

When a task stops because of an exception, ok-spa immediately saves the game frame at the time of the failure to `screenshots/error/` (file names look like `<time>_error_<TaskClass>_<ErrorClass>_original.png`) and writes the path to `logs/ok-script.log` (`<TaskClass> error screenshot saved: screenshots/error/...`), `logs/ok-spa-diagnostics.jsonl`, and `logs/ok-spa-events.jsonl`, so a failure can be matched directly to the frame it happened on. The saved image still has the bottom-left UID masked according to the privacy setting.

- `screenshots/error/` is excluded from the 7-day aging of ordinary screenshots and is never wiped when debug mode is on or the screenshot folder grows past 300 MB; only the newest 40 error screenshots are kept.
- When you export logs on the Logs page, error screenshots are added to the archive first and are not subject to the "last 24 hours" window. Text logs come next, followed by other recent screenshots and images.
- Within the 20 MB export limit, error screenshots may use at most half of the space (up to 8 files, newest first). The newest error screenshot is kept even when it alone exceeds that share, so text logs always retain room. Binary files under `logs/` such as PNGs (for example MCP observation captures) no longer consume the text-log quota and are added only when space is left.
- The `export_info.txt` inside the archive lists the included error screenshots and any truncated log files, so you can confirm whether the export is complete.

## Local data

| Path | Purpose |
| --- | --- |
| `configs/` | App settings, task switches, progress, and related data |
| `ok_templates/` | Template images, annotations, and template groups |
| `reports/daily/` | Daily Tasks run reports, including the training result when that step is enabled and actually runs; the 30 most recent are kept |
| `reports/training/` | Standalone Auto Training reports, keeping the 30 most recent |
| `screenshots/` | Diagnostic screenshots saved when a task stops or needs manual review, if any; `screenshots/error/` holds the screenshots of exception stops |
| `logs/` | Run logs, diagnostic records (`ok-spa-diagnostics.jsonl`, `ok-spa-events.jsonl`), and development diagnostics |

`configs/estate-guard.json` prevents City Estate Income from claiming again while an earlier claim is still unconfirmed, `configs/daily-guard.json` protects reward and optional OCR claims, and `configs/training-guard.json` protects training charges and claims. See [Claim Guard](estate.md#claim-guard) for how to handle them. `configs/cardgame/` stores Redvine Card Game progress; to start over, follow [Pausing and Restarting](cardgame.md#pausing-and-restarting).
