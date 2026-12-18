# Settings and Configuration

Most options can be changed on the Settings and Tasks pages in ok-spa. There is no need to edit configuration files by hand; changes are saved under `configs/` in the app directory.

## Shortcuts

| Action | Default shortcut |
| --- | --- |
| Start, pause, or resume execution | `F9` |
| Stop execution and clear one-time tasks in the queue | `Ctrl+Alt+F8` |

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

## Interface and task icons

When the interface language is Simplified Chinese, the Settings page and the headings, groups, buttons, field help, and dropdown choices on Basic Options, Game Launch, App Launcher, and Notification are also shown in Chinese. Configuration keys, stored values, and logs remain in English, so existing configurations need no migration.

A search field at the top of the Settings page filters sections as you type. All entered keywords must match, and the search checks headings, field help, buttons, and dropdown choices. A message appears when nothing matches; clearing the field restores every section and returns to the top.

Credential fields such as notification API tokens, passwords, secrets, and webhook URLs are masked with dots by default so they are not exposed in screenshots or demos. Use the eye button beside the field to reveal them temporarily or hide them again; the stored value is unchanged. Ordinary server hosts, chat IDs, and other non-credential fields remain visible.

Each built-in task has its own line icon, using the same theme palette in the task list and the task detail header. Tile fill, outline, and artwork adapt automatically when you switch between light and dark themes. Custom tasks without artwork keep their initials. Icons always keep their regular theme colors and full contrast; they never turn gray or change color when a task is disabled, waiting, running, or paused, and they carry no badge or dot. Icons identify tasks; the existing status labels, switches, and action buttons communicate state.

Collapsible trigger groups such as Combat Assist use the same fine-line chevrons as the rest of the app. The chevron flips when the group is expanded or collapsed, and hovering uses the standard control background.

Task settings and grouped settings sections show Reset only after their values differ from the defaults. Resetting first explains what will be lost and asks for confirmation.

## Notification channels

The Notification page groups delivery providers into separate cards: system tray, Bark, Discord, Telegram, WeCom, QQ Bot, PushPlus, SMTP email, and the unstable QQ / WeChat desktop clients. Each channel keeps its own master switch, and its detail fields appear only after it is enabled. Grouping changes only the presentation; configuration keys and delivery behavior stay the same.

## Templates and groups

The Templates page organizes screenshots by the UI they represent. A group bar at the top helps manage multiple samples:

- **Create a group**: enter a name to create it and switch to it automatically. New screenshots are assigned to the active group.
- **Rename a group**: changes only the group name, not the templates inside it.
- **Move templates in or out**: select templates and use the group controls to assign them to the current group or return them to ungrouped.
- **Delete a group**: only removes the group assignment. Template images and recognition data are not deleted.

The group filter and the create, rename, delete, and move actions share the page-title row. The four management actions are icon buttons whose names and purposes appear on hover. When the window narrows, the search field contracts first to leave room for the group controls. Template search works together with the current group filter, making it easier to find a particular sample among several similar captures. Templates and groups are stored under `ok_templates/`.

## Updates

Use **About → App update** to check for and download a new version. Only standalone release packages support in-app updates; a source checkout never updates itself.

When the release provides an incremental patch matching the installed version, the app downloads that patch first and replaces only added or changed files. Files removed by the new version are cleaned up automatically; user configuration and logs are left untouched. If no patch matches, the patch fails verification, or it is not smaller than the full archive, the updater falls back to ranged or full downloads automatically.

If downloads from GitHub are slow, open **GitHub Mirror** and enter either a mirror prefix such as `https://gh-proxy.com/` or a full URL template containing `{url}`. Leave it blank to connect to GitHub directly. The mirror is used only to download update files; checking the version list still contacts `api.github.com`. Use only mirrors you trust.

## Local data

| Path | Purpose |
| --- | --- |
| `configs/` | App settings, task switches, progress, and related data |
| `ok_templates/` | Template images, annotations, and template groups |
| `reports/daily/` | Daily Tasks run reports, including the training result when that step is enabled and actually runs; the 30 most recent are kept |
| `reports/training/` | Standalone Auto Training reports, keeping the 30 most recent |
| `screenshots/` | Diagnostic screenshots saved when a task stops or needs manual review, if any |
| `logs/` | Run logs and development diagnostics |

`configs/estate-guard.json` prevents City Estate Income from claiming again while an earlier claim is still unconfirmed, `configs/daily-guard.json` protects reward and optional OCR claims, and `configs/training-guard.json` protects training charges and claims. See [Claim Guard](estate.md#claim-guard) for how to handle them. `configs/cardgame/` stores Redvine Card Game progress; to start over, follow [Pausing and Restarting](cardgame.md#pausing-and-restarting).
