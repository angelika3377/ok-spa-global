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

If the game cannot be detected automatically, enter the game executable, the game root folder, or the launcher folder here.

### Launching the game

When you start the game explicitly or run a manual task that needs the game, ok-spa first tries its built-in quick launch to skip the official launcher wait. If the game is already running but its window is minimized or in the background, the app restores and foregrounds the existing window instead of starting a second copy.

### Resume when the game window is ready

This option is on by default. When the app first sees a usable game window, or the game returns after being minimized or moved offscreen, the executor resumes automatically if it was paused. This only resumes execution; it does not start the game.

Opening ok-spa or toggling the main switch in the top-right corner never starts the game or brings its window forward. The game is brought to the foreground only after a manual task has started and is ready to run.

## Display and input

### Resolution and aspect ratio

Task templates are calibrated mainly for **16:9**. A common resolution such as 1920×1080 is recommended, with a minimum client resolution of 1280×720.

16:10 is kept only for legacy templates and is not fully supported by every task. Other aspect ratios, windowed mode that changes the ratio, cropping, and scaling can all cause recognition failures. Only Simplified Chinese game UI is supported.

### Foreground operation and mouse/keyboard input

ok-spa reads task progress from screen recognition and sends real mouse and keyboard input by default.

- Keep the game window visible while a task runs, and avoid using the mouse and keyboard yourself.
- Background trigger tasks do not bring a background game to the foreground. They act only when the game is already focused.
- Do not run the app or game in a low-privilege child process, Windows Sandbox, or a session without an interactive desktop. Screen capture or input may not work there.
- If frames stop updating, first check whether the game is minimized, fully covered by another window, or running with insufficient permissions.

Auto Battle, Auto Resolve, and Auto Dodge also require the matching assistance options enabled in the game. See [Combat Assistance](tasks.md#combat-assistance).

## Templates and groups

The Templates page organizes screenshots by the UI they represent. A group bar at the top helps manage multiple samples:

- **Create a group**: enter a name to create it and switch to it automatically. New screenshots are assigned to the active group.
- **Rename a group**: changes only the group name, not the templates inside it.
- **Move templates in or out**: select templates and use the group controls to assign them to the current group or return them to ungrouped.
- **Delete a group**: only removes the group assignment. Template images and recognition data are not deleted.

Template search works together with the current group filter, making it easier to find a particular sample among several similar captures. Templates and groups are stored under `ok_templates/`.

## Updates

Use **About → App update** to check for and download a new version. Only standalone release packages support in-app updates; a source checkout never updates itself.

When the release provides an incremental patch matching the installed version, the app downloads that patch first and replaces only added or changed files. Files removed by the new version are cleaned up automatically; user configuration and logs are left untouched. If no patch matches, the patch fails verification, or it is not smaller than the full archive, the updater falls back to ranged or full downloads automatically.

If downloads from GitHub are slow, open **GitHub Mirror** and enter either a mirror prefix such as `https://gh-proxy.com/` or a full URL template containing `{url}`. Leave it blank to connect to GitHub directly. The mirror is used only to download update files; checking the version list still contacts `api.github.com`. Use only mirrors you trust.

## Local data

| Path | Purpose |
| --- | --- |
| `configs/` | App settings, task switches, progress, and related data |
| `ok_templates/` | Template images, annotations, and template groups |
| `reports/daily/` | Daily Automation run reports, keeping the 30 most recent |
| `screenshots/` | Diagnostic screenshots saved when a task stops or needs manual review, if any |
| `logs/` | Run logs and development diagnostics |

`configs/estate-guard.json` prevents City Estate Income from claiming again while an earlier claim is still unconfirmed. See [Claim Guard](estate.md#claim-guard) for how to handle it. `configs/cardgame/` stores Redvine Card Game progress; to start over, follow [Pausing and Restarting](cardgame.md#pausing-and-restarting).
