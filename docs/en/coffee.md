# Coffee Workshop

Coffee Workshop automates service at the café: it reads customer orders, prepares and delivers drinks, plays heat and milk-foam minigames when needed, and completes settlement and reward collection.

Start the task from the open world or main menu and it navigates to the Coffee Workshop entrance and enters the service screen; if you are already inside, it starts directly. Once started, it consumes actual service opportunities and claims rewards, but **never buys stamina or refills it**.

## Before starting

- Coffee Workshop is unlocked; you can start from the open world or main menu, or already be on its service screen.
- The game uses Simplified Chinese UI, a resolution of at least 1280×720, and a 16:9 picture. Its window must be displayed normally, not minimized or fully covered.
- You have enough stamina for the number of rounds you plan to run. If you only want to finish remaining attempts, check your current state first.
- Do not use the mouse or keyboard while the task runs, and do not run another one-time task at the same time.

With **Daily** or **Fast** selected, a workshop that opens on the Peak service tab is switched to the Daily service tab once. If the level list does not appear within 6 seconds, the task stops.

## Automatic navigation

- When started in the open world, the task opens the main menu, City Trends, and the activity hub as confirmed by the screen, selects Coffee Workshop, fast-travels, and walks up to the counter. Walking holds `W` for tiered durations of 0.12, 0.22, and 0.36 seconds: it starts with two short steps, then lengthens by one tier after every two steps while the target stays visible. Every release is followed by fresh recognition, walking stops as soon as the interaction prompt is confirmed, and losing the target or taking another action resets to the shortest tier. It presses `F` to enter only after the entrance prompt is confirmed on two consecutive frames.
- If the task starts on the Coffee Workshop service screen, it begins directly without sending navigation input or resetting the current service state.
- Every click or key press checks that the current page and next step match a known transition. Navigation stops and reports the reason if the page is unrecognized, the entrance prompt does not appear, templates are incomplete, the step or time limit is reached, or three `F` presses at the entrance get no response. It does not click blindly.
- Navigation only reaches the entrance. It never buys or refills stamina and does not change the selected `Mode`.

## Service modes

Choose a mode under `Mode` in the task settings. The default is **Daily**.

| Mode | How it works | When it ends |
| --- | --- | --- |
| Daily | Serves customers through the daily flow, handles non-full-star daily stages, and plays minigames automatically | Ends normally when there are no more daily stages available |
| Fast | Serves in quick rounds of 5 cups, settles and claims rewards, then begins the next round | Cancels and exits when an insufficient-stamina prompt appears |
| Peak | Repeats the full peak-service flow: customers, preparation, minigames, settlement, and rewards | Cancels and exits when an insufficient-stamina prompt appears |

In every mode, the task never clicks to buy stamina, refill stamina, or exchange other resources for it. If a refill prompt appears, it cancels and stops instead of spending resources to continue.

## What it handles automatically

- Recognizes the Coffee Workshop menu, customer orders, drink recipes, service progress, settlement, and reward screens.
- Prepares and delivers drinks according to orders, including heat, milk-foam, and similar minigames that normally require manual input.
- Claims available rewards after a round and decides whether to continue based on the selected mode.
- Uses a shorter main-loop poll and shorter step-specific settling pauses for cup selection, preparation, the next round, starting, and reward screens instead of a fixed several-second wait after clicking Start. Within one captured frame each template is matched at most once, and every new capture discards those results, so a hit from the previous frame is never reused as confirmation for the current one. It still stops when a start transition times out, actions keep getting no response, or a screen cannot be confirmed.
- Releases any keys held by the task, such as Space during a long-press minigame, when execution is paused or stopped, the game window becomes invalid, the input safety check fails, or the picture stops updating.

## When the task stops

The following are not treated as normal completion. The task stops or waits for manual review:

- the game is minimized, its window becomes invalid, the picture stops updating, or it no longer shows the expected service screen;
- you pause the executor or turn off the Coffee Workshop task;
- stamina runs low or a refill prompt appears;
- the screen stops changing for a long time, actions keep failing, or a key screen or order cannot be recognized reliably;
- the task reaches its configured step or retry limit.

When it stops, the screen state is usually left in `screenshots/` or the log. Check where the game actually stopped and restart from the matching screen. Do not run it repeatedly without understanding why it stopped.

For your first run, keep the default Daily mode and watch one round to confirm recognition and your settings work. Changing resolution, UI scale, or game language may require recalibrating templates. Aspect ratios other than 16:9 are not supported.
