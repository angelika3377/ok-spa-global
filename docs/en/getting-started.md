# Quick Start

This page shows you how to install ok-spa on Windows and run your first task safely.

## Download and install

1. Open [ok-spa Releases](https://github.com/yiboTvT/ok-spa/releases/latest) and download the latest Windows package.
2. Choose either the installer (`setup`) or the full archive (`full`). Both include the Python runtime and dependencies needed to run the app, so no separate development environment is required.
3. For the installer, follow the setup wizard. For the full archive, extract it completely to a folder where you have write permission. Do not run it directly from the archive preview.

## First run

1. **Launch the game and log in.** Enter the main screen first so you can watch whether ok-spa recognizes it and operates correctly.
2. **Open ok-spa.** The app only opens its own window. It does not start the game or bring it to the foreground automatically.
3. **Check the basic settings.** If the game is not in its default location, set `Game Path` under [Game Launch settings](configuration.md#game-launch-and-path). Keep the game UI in Simplified Chinese, at a client resolution of at least 1280×720, with a 16:9 aspect ratio.
4. **Choose the tasks you need.** Background trigger tasks are on by default. For your first run, turn off anything you do not need on the Tasks page and keep only what you are watching.
5. **Start a task.** For background assistance, enable the appropriate trigger task and keep the game window displayed normally (default input requires the game in the foreground). To run daily steps, open the **Daily Tasks** page in the sidebar and use **Start** there. The page is read-only by default and skips Auto Training; to include training in the routine, enable that row, choose its dungeon category and specific dungeon, and turn read-only off. The standalone **Auto Training** entry is also retained: choose its dungeon in that entry's own settings, then start it from the one-time task list. City Estate Income, Coffee Workshop, and Redvine Card Game still start from that list.

## Pause, resume, and stop

| Action | Shortcut or location | Effect |
| --- | --- | --- |
| Start, pause, or resume | `F9` | Toggles whether the executor is running |
| Stop and clear the queue | `Ctrl+Alt+F8` | Stops the current task and clears any one-time tasks waiting to run |
| Stop the current task | Stop button on the Tasks page | Stops only the task that is currently running |

When a task is paused or stopped, it releases any keyboard keys or mouse buttons it was holding. Use Stop to end a run; switching away from or minimizing the game is not a substitute.

## Keeping runs stable

- **Keep the game window displayed normally and in the foreground.** Tasks use real foreground mouse and keyboard input by default. Switching to another window interrupts actions that need foreground focus; minimizing or fully covering the game may also stop frame updates and end a task early.
- **Do not use the mouse or keyboard at the same time.** The task sends input while it runs, so manual input will interfere with it. Run only one one-time task at a time.
- **Use a normal Windows desktop session.** Running the app or game in a low-privilege process, sandbox, or session without an interactive desktop can prevent screen capture or input.
- **Start with low-risk features.** Use read-only preview or settings that do not claim rewards first. Once you have confirmed the readings are correct, decide whether to enable claims, travel-pass spending, or other actions.

Once you know what each task does, choose one from [Tasks at a Glance](tasks.md). To run from source or contribute, see [Development and Release](development.md).
