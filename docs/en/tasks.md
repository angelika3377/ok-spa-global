# Tasks at a Glance

ok-spa has two kinds of tasks:

- **One-time tasks** run once when you start them manually.
- **Background trigger tasks** stay enabled on the Tasks page. The executor checks the game screen repeatedly and acts when the matching screen or prompt appears.

All tasks support Simplified Chinese game UI only and require the game window to be displayed normally. They use real foreground mouse and keyboard input through `Pynput` (falling back to `PyDirect`) by default, so keep the game in the foreground while tasks run. Testing showed that `PostMessage` cannot switch training category tabs and breaks Auto Battle, so it is no longer the default. To keep using the PC while tasks run in the background, switch the capture method to the ChildSession child session; see "Background operation in a child session (ChildSession)" in [Settings and Configuration](configuration.md). Read [Settings and Configuration](configuration.md) first.

## One-time tasks

One-time tasks never start just because the app is open. Daily steps are started only from the dedicated **Daily Tasks** page in the sidebar; there is no separate Daily Automation card in the manual task list. **Auto Training has two entries**: it can run as the Daily Tasks training step (off by default, first in the default order; choose a dungeon and turn read-only off), or as a standalone manual task with its own settings. For the standalone entry, choose a dungeon category and a specific dungeon in its second-level list first (the default `暂未选择` does not run), then start it from the task list. The other tasks require you to enter their activity screen first.

| Task | Start from | What it does |
| --- | --- | --- |
| [Daily Tasks](daily.md) | The **Daily Tasks** sidebar page; be on the game's main screen before starting | Uses twelve independent switches to enable and freely reorder the integrated daily steps: Auto Training (off by default), ordinary City Estate income and the free rewards on 城中漫游/侦探行令/阶段计划 (all on by default), plus optional off-by-default OCR sign-in and visually calibrated mail claim-all sections. The Auto Training row exposes dungeon, mode, run count, multiplier, and timeout settings. The default read-only preview skips training; running it requires read-only off and a complete dungeon selection |
| [Auto Training](daily.md#auto-training) | Start the standalone entry from the task list; for the Daily Tasks training step, enable that step, choose a dungeon, and turn read-only off | Navigates to the chosen dungeon and takes the highest unlocked difficulty; runs until stamina is insufficient, for a fixed number of rounds, or with the configured claim multiplier. The standalone entry has no read-only mode and actually spends stamina and claims rewards; it never chooses a party, buys stamina, or handles the weekly party-page flow. Offline tests only; not yet verified end to end in the live game. See [Auto Training details](daily.md#auto-training) |
| [City Estate Income](estate.md) | Game main screen | Reads the forecast, balance, and cooldown of ordinary income. Previews by default; claiming is optional |
| [Coffee Workshop](coffee.md) | Open world, main menu, or already inside the Coffee Workshop service screen | Navigates to the entrance and presses F to enter (or starts directly when already inside), serves customers, prepares drinks, and handles minigames in Daily, Fast, or Peak mode |
| [Redvine Card Game](cardgame.md) | Open world, main menu, or already inside the Redvine Card Game screen | Navigates to the entrance (or starts directly and resumes progress when already inside), reads your hand, plays cards, discards, handles in-game shop trades, and settles. Reward claiming is off by default; enabling Claim Rewards costs 5 travel passes per claim |
| [Auto Redeem Codes](redeem.md) | Any game screen; start it manually | Presses Esc back to a recognized screen, then follows Settings > Account > Redemption Code. Enters and submits each active online code, four built-in codes, and any custom codes, verifying the field text before confirming. See [Auto Redeem Codes details](redeem.md) |

## Combat Assistance {#combat-assistance}

Combat assistance consists of five independent trigger tasks: **Auto Battle**, **Auto Resolve**, **Auto Dodge**, **Auto Skill Dial**, and **Auto F Prompts**. They act when a matching combat screen or prompt is recognized while the game is in the foreground. With ChildSession, "foreground" means the game window is in front inside the child session, and tasks bring that window forward within its own session. Auto Resolve and Auto Dodge check for prompts every 0.04 seconds to shorten the wait after a brief prompt appears.

Before using them, enable **Simplified Combat** and **Offensive Assist** in the game. ok-spa is not a complete combat AI: it does not move your character, find paths, turn the camera, select targets, or switch characters. Bring your character to the fight yourself. Without Simplified Combat enabled in the game, Auto Battle sends no combo input.

### Auto Battle

- After recognizing the Simplified Combat skill bar, with `Auto Lock` enabled (the default), presses `Lock Button` (middle mouse by default) once to try to lock a target, then holds the left button to perform basic combos. With `Auto Lock` off, it holds left only after you lock a target manually. It does not press again when a locked reticle is already visible. You can still lock a target manually; Auto Battle does not cancel or repeatedly switch an existing lock.
- Combat effects can briefly hide the skill bar. By default, the hold survives gaps shorter than 0.35 seconds and is released after longer gaps. It resumes only after the bar is confirmed visible again. Adjust this grace period with `HUD Loss Grace (s)`.
- The task settings also expose `Lock Threshold` (reticle score for treating a target as already locked), `Combat HUD Threshold` (score for recognizing the combat HUD), and `Lock Session Gap (s)` (how long without the HUD before a new fight gets another automatic lock click). The defaults are suitable for normal use.
- Immediately releases the left button and ends the current lock session when the game window becomes invalid, the screen pauses, the task is turned off, the executor is paused, or the input safety check fails. It reassesses the next combat session after conditions are met again.
- When Auto Resolve or Auto Dodge needs the mouse or keyboard, Auto Battle releases the left button first. It resumes holding it afterward only if the skill bar is still visible.
- If you interrupt the combo during Auto Battle's hold with a manual left click, a right-click (resolve), or left `Shift` (dodge), the next check (within about 0.12 seconds) notices that the button was released or the combo was broken and presses the left button again, without waiting for Auto Resolve or Auto Dodge to trigger. This detection applies only to the default Pynput / PyDirect real foreground input while the game window is in the foreground and the skill bar is still visible.
- `Auto Skill` and `Auto Ultimate` (both on by default) press `E` or `Q` once its icon was lit in two checks in a row; `Q` goes first when both are ready. Change the keys with `Skill Key` and `Ultimate Key`. A visible resolve or dodge prompt goes first. While Cynthia II's dial is shown, and for 2 seconds after it, Auto Battle leaves `E` and `Q` alone and Auto Skill Dial takes over. An icon that cannot be read clearly is never pressed.

### Auto Resolve

- Recognizes a visible resolve prompt and right-clicks at the current mouse position without first moving onto the prompt icon.
- Triggers only while the prompt is visible. Keep the game screen clear and uncovered, and do not rely on it when the game is paused or unresponsive.

### Auto Dodge

- After recognizing a dodge prompt, releases any held mouse button and presses the dodge key.
- The default dodge key is left `Shift`. If you rebind dodge in the game, select the same key under `Dodge Key` in the task settings, or dodges may not trigger.
- When Auto Battle is enabled at the same time, Auto Dodge checks whether the skill bar is still in a combat-ready state after a dodge before resuming the held left button.

### Auto Skill Dial

- Cynthia II's skill shows a round dial with an `E` keycap while she bounces. Start the skill yourself or let Auto Battle do it; the task then presses `E` while the pointer is on the yellow arc, and right away when the whole circle is yellow.
- The dial is recognized on 16:9 screens from 1280 × 720 and has no text, so the client language does not matter. If you rebind the skill in the game, set the same key under `Skill Key`.
- If presses land late, raise `Input Delay (s)` a little; if they land early, lower it.
- It does nothing while Auto Training controls the fight.

### Auto F Prompts

- `Finisher`: when the red ring with an `F` appears on a broken enemy, presses `F` once. It must see the ring twice during a fight, and resolve and dodge prompts come first.
- `Quick-Time Disc`: when a round disc with an `F` appears, holds `F` until the disc is gone, and taps instead once the disc flashes yellow. If the disc has not ended after 12 seconds, it is left to you.
- Works on 16:9 screens from 1280 × 720 and has no text to read, so the client language does not matter. Only prompts drawn with the `F` key are recognized, and ordinary ones such as picking up items are ignored.
- It does nothing while Auto Training controls the fight.

!!! tip "Turn off what you do not use"
    All five combat assistance tasks are on by default. If you only want Daily Tasks, Coffee Workshop, or Redvine Card Game, turn off the combat tasks you do not need on the Tasks page.

## Background trigger tasks

In addition to combat assistance, the following tasks check the screen repeatedly while enabled. They are on by default and can be turned off individually on the Tasks page.

Screen recognition in these tasks keeps the original templates and thresholds. A direct match is used unchanged when it succeeds. Only a failed direct match falls back to grayscale contour matching, which is more tolerant of darker, brighter, or slightly resized renders. The fallback does not edit template images or accept low-scoring results.

### Auto Login

When the login title screen is visible, clicks `CLICK TO START` at the bottom to enter the game. It only handles that start click and does not replace account login, CAPTCHA, server selection, or game updates.

The login screen is checked every second and the default click cooldown is 1 second; if the login screen is still visible after the first click, the next check clicks it again. A saved default 10-second cooldown is migrated to 1 second once on upgrade; you can still change it manually afterward. It clicks only when the game window is in the foreground, so keep the window displayed normally and in front.

### Auto Advance Story

By default, it automatically clicks the advance prompt at the lower right of story dialogue. When story subtitles are visible but no clickable advance prompt is found, it sends Space to advance the dialogue. When a dialogue offers exactly one answer, it presses F to choose it; two or more answers are left for you.

- **Story skipping is off by default.** Only after you turn on "Skip Story" in the task settings does it click Skip buttons and the confirm button in the "Skip Story" dialog (risky wording such as reward, payment, or cost prevents confirmation).
- Character control and exploration screens do not trigger advancement. The task acts only while the game is in the foreground; before each click it moves the real mouse to wake the game's auto-hidden cursor, then restores the cursor position. With ChildSession the pointer is handled by the child-session agent, so the mouse on your desktop is not moved. It cancels the click if the game leaves the foreground, the window becomes invalid, the screen pauses, the task is stopped, the executor is paused, or the input safety check fails.
- After clicking the initial Skip button with "Skip Story" enabled, the task enters a confirmation observation phase. During this phase it only accepts the "Skip Story" confirmation button and never repeats the initial Skip button or advances dialogue. The phase lasts at least 4 seconds and completes the required confirmation observations, so a brief confirmation dialog is not missed by polling delays.
- **Only answer.** `Pick Only Answer` (on by default) counts the speech-bubble icons of the answers, so it works in every game language. It presses F after seeing the same single answer twice, leaves answers that mention spending to you, and stops after three presses that change nothing.
- For unattended play, configure `Skip Story` (off), `Click Cooldown (s)` (1 second), and `Match Threshold` (0.8).

### Auto Collect Clues

Once you enter the clue collection screen, recognizes the clue icons currently visible and clicks them one by one.

- **On 16:9, the screen title is recognized only in the upper-right corner.** The task matches the clue-collection interface marker in a small region around its upper-right title area, so ordinary scenes no longer trigger a full-frame search on every poll and hold up other trigger checks such as auto-resolve and auto-dodge. When the title is not recognized, the lower-right search prompt still serves as a fallback; legacy aspect ratios such as 16:10 keep the full-frame search for compatibility.
- **The same clue can have several icon appearances.** For example, "Clue 1", "Clue 2", and "Clue 3" may be animation styles of the same type of clue, not a fixed set of three targets. In addition to those three appearance samples, the task uses a "Clue Core" template for the stable white bullseye at the center, so it can recognize new appearances whose outer glow changes substantially. A clue is collected only once when several samples match the same position.
- **English client and faded markers.** The English title "Press to collect evidence" is recognized on 16:9 as well. The "Clue Core" template uses a lower threshold (0.65, or your `Match Threshold` when that is lower), so markers dimmed by fading or by a bright background are also clicked.
- **The number shown varies.** There may be 1–5 or more in a scene. The task processes as many as are visible and does not assume a fixed count.
- If an icon disappears after a click, it continues with the remaining visible clues. If the icon is still there, it retries after a short wait. It does not click outside the clue collection screen or unlock clues.
- **Moves the camera to keep searching when no clues are visible.** When the screen title or the lower-right search prompt confirms that clue searching is active but no clickable clue is visible, the task holds `S` for about 0.8 seconds to move the camera, releases it, waits about 0.2 seconds for the view to settle, and scans again. It keeps collecting any clues it finds. The lower-right prompt serves as a fallback when the title is not recognized. The camera rests for 4 seconds after a clicked clue, while its description hides the other markers, and stops after 10 moves without finding a clue. If "End Observation" is already present, it is clicked first; the task does not press `S` after leaving the search screen.
- **Clicks "End Observation" after collecting the clues.** Only when no clickable clue icon remains does the task look for the "End Observation" button at the lower right and click it, so it does not finish the observation early. It recognizes the right-hand completion button whether "End Observation" appears alone or beside "Continue Observing", and does not accidentally click the continue button on the left. Before clicking, it also verifies that the button area contains the "End Observation" text, so similar gold buttons on other screens, such as the "Renew" button in a monthly card shop, are not mistaken for it. If the button has not disappeared after the click, the task waits about 5 seconds before retrying, still under the shared click cooldown and input safety checks.
- **Adjust the pace between clue clicks.** `Clue Click Interval (s)` (default 1 second) sets how long the task waits after clicking one clue before it may click the next clue. `Click Cooldown (s)` remains the shared minimum cooldown for all automatic clicks, and both apply. The interval only paces clue-to-clue clicks; the final "End Observation" click still follows only the shared click cooldown.

See each task page for its detailed flow, stop conditions, and recovery steps.
