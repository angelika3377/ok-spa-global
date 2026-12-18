# City Estate Income

City Estate Income recognizes and handles one **ordinary income** payout. It does not handle other estate activities or daily features.

The task starts from the game's main screen, opens **City Trends → Estate → City Estate**, and reads the forecast, current balance, and cooldown of ordinary income. **It only previews by default and does not claim.**

## Before running

- The game is logged in and on its main screen, with Simplified Chinese UI and a visible 16:9 picture.
- If you plan to claim, first check that the forecast, balance, and cooldown read by the task match the game screen.
- Check for an old [claim guard](#claim-guard). If one exists, verify and resolve it before claiming again.

## Settings

| Option | Default | Description |
| --- | --- | --- |
| `Read Only (No Claim)` | On | Reads the forecast and balance and returns to the main screen without claiming. Turn it off to actually claim |
| `Accept One Extra Column` | Off | After a claim, allows the balance reading to have one more digit column than the forecast. Use only when this is caused by rounding in the game; keep it off when unsure |

## What happens

1. It enters the City Estate income screen from the main screen and reads the ordinary income status.
2. In read-only mode it does not click the claim button. It records the result and returns to the main screen.
3. In claim mode, it confirms across two consecutive frames that the forecast is claimable and that the claim state, rate, and digit completeness agree. Ordinary ticking of the amount and balance does not count as a screen change. Immediately before clicking, it rechecks a new frame and uses that frame's amount, balance, and button position.
4. It checks the balance change and cooldown state after claiming, then presses `Esc` to return to the main screen.

If the screen is not the expected one, a required number cannot be read, the income is no longer claimable, the claim result cannot be confirmed, the game window becomes invalid, or the picture stops updating, the task stops instead of continuing to click. Brief recognition noise before the click triggers another fresh-frame check; once the reward is already shown cooling down, no claim click is sent. Always rely on what the game actually shows as the final state.

## Claim Guard {#claim-guard}

Before clicking to claim, the task writes a record to `configs/estate-guard.json`. This prevents claiming again while the result of an earlier claim is still unconfirmed.

The reward sections on the **Daily Tasks** page (城中漫游, 侦探行令, 阶段计划) use a separate `configs/daily-guard.json` in the same directory under the same rules: while a pending record exists, the reward part does not run and the report is marked Blocked. Check the matching in-game page first, then delete the matching file; the estate guard and the reward guard do not replace each other.

Auto Training uses `configs/training-guard.json` to protect charges and settlement: while a pending record exists, training does not run through the Daily Tasks step, the standalone Auto Training entry, or even a read-only preview. Confirm the actual stamina and reward state on the dungeon claim page first, then handle that file. It does not replace the estate or reward guard.

The record is kept when:

- waiting for the balance or cooldown to change after a claim times out;
- the balance changes differently from expected, or the claim result cannot be confirmed;
- the claim click fails, or the task is stopped or crashes during the claim phase.

While a claim guard exists, City Estate Income and the Daily Tasks page refuse to run and send no game input.

### How to resolve it

1. **Check the game first.** Manually open City Estate in the game and inspect the ordinary income button, balance, and cooldown to determine whether the claim went through.
2. **Stop related tasks.** Make sure no related task is still running on the Tasks page.
3. **Confirm what the record refers to.** Review the run report, logs, or screenshots to confirm that `configs/estate-guard.json` corresponds to this unconfirmed claim.
4. **Clear the guard.** Once confirmed, manually delete the file. Run once in read-only mode to verify the screen is recognized correctly before deciding whether to claim again.

Do not delete the guard just to make the warning go away. When in doubt, verify the actual state in the game first.

## Troubleshooting

### Why didn't it claim?

`Read Only (No Claim)` is on by default. Make sure you changed the settings of the task you actually ran: City Estate Income and the Daily Tasks page each use their own configuration. Standalone Auto Training has no `Read Only` setting: once a dungeon is selected and it is started, it runs real training.

### Why is there a balance mismatch?

Keep `Accept One Extra Column` off and compare the forecast with the received balance yourself. Enable it only if you have confirmed the difference comes from in-game rounding.

### The task stays on one screen.

Check that the game window is displayed normally, is not minimized or fully covered, and uses a 16:9 picture. Look in the task report and `screenshots/` for any diagnostic captures.

### It stopped recognizing the screen after a game update.

Updates can change layouts or fonts and may require recalibrating templates. Keep the screenshots and logs from that run when reporting the issue.

Before enabling actual claims for the first time, run in read-only mode to confirm the readings are reliable, and decide for yourself whether to accept the risk of claiming.
