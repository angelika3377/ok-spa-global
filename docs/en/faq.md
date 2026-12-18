# FAQ

## Where should I start?

Read the [Quick Start](getting-started.md). In short: download the latest installer or full archive from Releases; launch the game and log in to the main screen; open ok-spa and check the game path and display settings; turn off any resident tasks you do not need; then choose your steps on the [Daily Tasks](daily.md) page in the sidebar or start another manual task from the task list. For your first run, begin with read-only previews or settings that do not claim rewards, and confirm the recognition matches the game screen before enabling claims. The training step on Daily Tasks is off by default and skipped by its read-only preview; the standalone Auto Training manual entry has no read-only mode. Both really spend stamina and are not recommended for a first run.

## Which systems, resolutions and game languages are supported?

ok-spa is a Windows desktop app for Windows 10 / 11. Templates are calibrated mainly for 16:9, with a game client resolution of at least 1280×720; 16:10 is kept only for legacy templates and not every task is adapted to it. The game interface is supported in Simplified Chinese only. Keep the game window displayed normally, and do not minimize or fully cover it while tasks run.

## Which tasks claim rewards or spend resources?

City estate income enables Read Only by default, so it only previews and does not claim. Daily Tasks in the sidebar is also read-only by default and runs only the enabled estate step; when Read Only is turned off, enabled and fully configured steps actually claim or run training. Auto Training is the seventh independent step on Daily Tasks, off by default and requiring a dungeon category and specific dungeon. The standalone manual entry has no read-only mode: once a dungeon is selected and it is started, it directly spends stamina and claims rewards. Both entries have offline tests only and have not yet completed live-game verification. Opening check-in and one-click mail claiming are experimental OCR steps that are off by default and have not yet been calibrated against the current game client in live testing. Redvine Card Game skips rewards by default; enabling Claim Rewards costs 5 travel passes per claim. The Coffee Workshop actually runs, settles and claims rewards once started, but never buys or refills stamina. The story task only advances dialogue by default and does not skip. Only when Skip Story is enabled in the task settings does it click the skip button and confirm the dialog, skipping story scenes it encounters, including scenes you might want to read for the first time. Check every task switch and default before starting.

## The mouse and keyboard are busy while a task runs. How do I pause or stop?

Combat assistance and tasks that rely on on-screen clicks send real foreground mouse and keyboard input by default, so do not manually operate the mouse or keyboard at the same time. Keep the game in the foreground while they run; switching to another window pauses or disables Auto Battle, Auto Resolve, Auto Dodge and actions that depend on foreground input. Auto Login and story advancement operate through background window messages and do not require the game to be in the foreground, but its window must still be displayed normally. Press F9 to start, pause or resume execution; press Ctrl+Alt+F8 to stop the current task and clear the pending one-time task queue; you can also use the stop button on the task page.

## Why doesn't combat assistance move my character or cast skills?

ok-spa is not a complete combat AI: it does not move your character, find paths, turn the camera, select targets or cast active skills. Bring your character to the fight yourself and enable Simplified Combat and Offensive Assist in the game. Auto Battle, Auto Resolve and Auto Dodge are three resident tasks you can switch on or off independently; they are on by default, so turn them off when you do not need them. Auto Battle tries once to lock a target with the middle mouse button in each new fight (Auto Lock is on by default), then holds the left button to combo; you can turn off Auto Lock or change the lock button in the task settings.

## How do updates work? Will I lose my settings?

Standalone release packages support in-app updates: check for and download new versions in About → App update. Running from source never self-updates. Settings and templates live in the `configs/` and `ok_templates/` folders of the app directory, so you can back them up before upgrading or moving.

## Can ok-spa get my account banned? Is my data uploaded?

Automation tools may violate the game's terms of service and lead to account penalties; assess the risk yourself before use. ok-spa runs locally: settings, task progress and diagnostic screenshots stay in the local app directory and are not uploaded. The project is still being adapted and tested, so begin with read-only previews or disabled-by-default features and check that the recognition matches the actual screen. Review the settings before starting resource-consuming tasks such as Auto Training.

## How do I report a problem?

Open an issue on [GitHub Issues](https://github.com/yiboTvT/ok-spa/issues) or [join QQ group 230128311](https://qm.qq.com/q/gkZUCKG3x6) (you can also click the “QQ群” button on the app’s About page). Include the ok-spa version, Windows version, game resolution, task name and reproduction steps, and attach the relevant logs from the `logs/` folder. Mask your UID, character name and personal paths in screenshots.
