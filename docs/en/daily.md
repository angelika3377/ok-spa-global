# Daily Automation

Daily Automation runs the integrated daily modules from one starting point and records the result.

**What is integrated:** ordinary City Estate income, plus three free reward pages — 城中漫游 (claiming finished task rows and the 20–100 activity-tier gifts), 侦探行令 (the 纪事 / 行录 one-click collect), and 阶段计划 (red-dotted stage rewards). There are also two **experimental OCR sections, off by default**: sign-in (only when exactly one `待领取` card and its same-column `领取` button are confirmed) and mail (only a single explicit `领取全部` / `一键领取`; it does not open or read messages and leaves single attachments alone). Neither has been calibrated against current live-client screenshots yet, so verify before enabling. Coffee Workshop and Redvine Card Game can now navigate from the open world or main menu to their entrance before starting (or start directly when already inside). Training, dispatch, stamina top-up, auto battle, auto resolve, auto dodge, and other activities have no reliable action adapters yet and are not part of Daily Automation. It therefore cannot complete every daily activity in the game for you.

The reward-page templates and flow are ported from [ok-sp](https://github.com/Els00Qan/ok-sp). Only the UI template patches needed to locate controls are kept (`assets/daily/ui.npz`); no upstream code is included.

The conservative recognition approach was also reviewed against [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp). Its sign-in, mail, and training modules provide read-only status hints rather than claim actions. The optional claim sections here are independent OCR implementations; no upstream templates or code were copied.

## Before running

- The game is logged in and on its main screen, with Simplified Chinese UI and a visible 16:9 picture.
- There is no unresolved [claim guard](estate.md#claim-guard). The estate part of Daily Automation uses `configs/estate-guard.json`, and the reward sections use a separate `configs/daily-guard.json` in the same directory. If either file exists, check the corresponding in-game state and resolve it first.
- Decide whether this run is a preview or an actual claim. Daily Automation uses its own settings; `Read Only (No Claim)` is on by default and it will not claim anything.
- After you turn off `Read Only (No Claim)`, the `Claim Daily Rewards` master switch is on by default, and each template reward page has its own switch that is also on by default: `Claim Roam Rewards`, `Claim Pass Rewards`, and `Claim Stage Plan Rewards`. `Claim Sign-in Rewards` and `Claim Mail Rewards` are off by default; enable them individually only if you want them and the live OCR readings are correct. Turn off the sections you do not need; if the master switch and all five section switches are off, the reward part does not run. It only claims and never spends: it does not buy levels, unlock passes, or confirm any purchase or choice dialog.

## What happens

1. It checks that the game is on the main screen and that no claim guard is pending. If a condition is not met, it does not operate the game.
2. It opens **City Moves → Estate → City Estate** and reads the forecast, balance, and cooldown of ordinary income.
3. In read-only mode it records the result without claiming. Only after you turn off `Read Only (No Claim)` does it click to claim, verify the balance change, and check the cooldown.
4. Once the main screen is confirmed, if read-only is off and `Claim Daily Rewards` is on, it runs the enabled reward sections in a fixed order (disabled sections are skipped and their pages are never opened):
   - **城中漫游**: presses `F2` for the to-do panel and switches to 城中漫游. It claims finished task rows whose progress is full (such as `进度3/3`), then the red-dotted gifts at 20 / 40 / 60 / 80 / 100 activity, and stops scanning that area once the 100 tier is claimed. Only buttons recognized as 领取 with their points badge are clicked; 前往 is never clicked.
   - **侦探行令**: opens it from the `Esc` menu. Only when the 纪事 or 行录 tab shows a red dot does it click that page's 一键收取 and handle the 已获得 receipt or the level-up prompt.
   - **阶段计划**: opens it from the `Esc` menu and claims only red-dotted stage rewards.
   - **Optional OCR sections (off by default)**: after the three template sections, if `Claim Sign-in Rewards` is enabled it opens 开幕签到 from the events entry and clicks only when exactly one `待领取` card and one same-column `领取` button are read consistently. It confirms with a receipt, a changed card state, or a receipt seen consistently for at least two frames within the window. If `Claim Mail Rewards` is enabled, it clicks only after two consecutive readings confirm a single explicit `领取全部` / `一键领取` on the mail page, then confirms via a receipt or the vanished claim control. Ambiguous or unrecognized pages stop without a click.
5. Each section tries to return to the main screen with `Esc`. The run is marked complete only if the estate module succeeded fully, every enabled reward and optional section finished, the game returned to the main screen, and no unconfirmed claim guard was left behind.

Every page state must read the same on two consecutive frames before any click. A red dot without a confirmed 一键收取 button stops that section instead of clicking blindly. If any section stops, later sections do not run; the task still tries to return to the main screen and reports partial completion or failure honestly.

If you switch windows, pause or stop the task, or the game screen stops updating, the run may end early. An incomplete run is never marked successful.

Before sending any input, the task confirms read-only that it has not been stopped, the game is still in the foreground, and you are not physically holding `Ctrl`, `Alt`, `Shift`, `Win`, or a mouse button. If that cannot be confirmed it refuses input and ends the run instead of trying again. Before every claim click on a reward page it writes a pending record to `configs/daily-guard.json`, which is cleared only after the screen confirms the receipt or the claimed state. A failed click, timeout, or inconsistent reading keeps the record; the reward part then does not run on the next attempt and the report is marked Blocked. Resolve it as for the estate claim guard: confirm the actual in-game reward state first, then delete the matching file manually. Do not delete the record just to keep the run going.

## Run reports

Each run saves a report in `reports/daily/`, keeping up to the 30 most recent reports. A report contains `city_estate`, `daily_rewards` when template reward sections actually ran, and `daily_extras` when optional OCR sections ran, with per-section results (`roam` / `pass` / `plan` / `signin` / `mail`). A disabled section is recorded as `disabled`; optional section outcomes include `claimed`, `already_done`, `waiting`, and `nothing_confirmed`. If the master switch or every section is off, no reward module runs and the report contains only `city_estate`.

| Result | Meaning |
| --- | --- |
| Completed | The estate module succeeded (preview or verified claim), every reward section finished, and the game returned to the main screen |
| Partial | Some steps ran, but a module or section did not complete fully. Check the report to see where it stopped |
| Failed | The run could not start or failed to execute, for example because it was on the wrong screen, recognition timed out, the window lost the foreground, or a claim could not be confirmed |
| Blocked | An unconfirmed estate claim guard or reward claim record exists, so the task did not continue |

A report helps you see what happened, but it does not replace checking your in-game balance. If a report says incomplete or you cannot tell whether a claim succeeded, follow the [Claim Guard instructions](estate.md#claim-guard) before trying again.

For your first runs, keep read-only mode on and compare the forecast and balance readings with the game screen. After turning read-only off, watch one full run report of the reward sections before relying on it daily.
