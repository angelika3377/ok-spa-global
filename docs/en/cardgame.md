# Redvine Card Game

Redvine Card Game recognizes the cards in your hand and the current board, then chooses plays, discards, and in-game shop trades. It also handles settlement and character changes.

Start the task from the open world or main menu and it navigates to the Redvine Card Game entrance; if you are already on the play screen, it starts directly and resumes existing match progress. It does not unlock the activity or buy extra attempts for you.

## Before starting

- The game uses Simplified Chinese UI, a resolution of at least 1280×720, and a 16:9 picture. Its window must be displayed normally, not minimized or fully covered.
- You have finished the tutorial; you can start from the open world or main menu, or already be on the Redvine Card Game hand screen with cards, target score, shop, and reward buttons displaying normally.
- Do not use the mouse or keyboard while the task runs, and do not run another one-time task at the same time.
- Check the reward setting: `Claim Rewards` is off by default. A run then skips rewards and **does not spend 5 travel passes**. Only when you turn it on does each reward claim cost 5 travel passes.

## Automatic navigation

- When started in the open world, the task opens the main menu, City Trends, and the activity hub as confirmed by the screen, selects Redvine Card Game, fast-travels, and walks up to the entrance. It presses `F` to enter only after the interaction prompt is confirmed.
- If the task starts on the Redvine Card Game screen, it begins directly without sending navigation input or clearing existing progress; the existing `state.json` and `character.json` resume logic takes over.
- Every click or key press checks that the current page and next step match a known transition. Navigation stops and reports the reason if the page is unrecognized, the interaction prompt does not appear, templates are incomplete, the step or time limit is reached, or the activity screen still cannot be confirmed after arrival. It does not click blindly.
- Navigation never buys extra attempts and does not change the `Claim Rewards` setting.

## What it handles automatically

- **Plays and discards:** reads the rank, suit, and count of your cards, then chooses a legal play or discard based on the current position. The strategy uses enhanced scoring and multi-step simulation synced with upstream v1.0.14: it samples unknown future draws and compares candidate routes in paired trials, preferring to save plays or grow "双射之冠" / "饱和集" when simulated win rates are close. With two plays left and no discard needed, it looks for a combination that reaches the target within those two plays instead of only maximizing the first play. If a key reading is uncertain, it stops rather than guessing.
- **Rounds and retries:** checks the target score, settlement state, and character progress after a play. It retries a lost round up to the configured limit and switches characters or difficulty as progress advances.
- **In-game shop:** trades for or refreshes cards using resources earned in the game, checking prices against resource changes. When upgrading a "拉格" (lager), it prioritizes the two hand types you have played most recently; when there is not enough history, it defaults to "成对" and "双发". It never tops up paid currency or buys stamina.
- **Avoids special choices:** it never selects "Redvine's End". If it encounters an option it cannot continue safely, a lack of resources, or a refill prompt, it cancels and stops.

The task interacts with the game only through ordinary mouse and keyboard input. It does not read or modify game memory or account data. It sends real foreground input by default, so keep the game in the foreground while the task runs.

## Settings

| Option | Default | Description |
| --- | --- | --- |
| `Claim Rewards` | Off | When off, reward settlement is skipped and no travel passes are spent. When on, each claim costs 5 travel passes, and the task stops if passes or stamina run out |

For your first run, leave `Claim Rewards` off and watch whether the task reads your hand correctly and completes a round. Enable it only after you are sure you accept the travel-pass cost.

## When the task stops

The task will not continue acting when:

- the game is minimized, its window becomes invalid, the picture stops updating, or it is fully covered;
- you pause or stop the task, or a retry or step limit is reached;
- cards, target score, settlement, shop prices, or other key information cannot be confirmed reliably;
- actions keep having no effect, or the screen makes no progress for a long time;
- rewards, stamina, or travel passes are insufficient, or a refill prompt appears;
- an unrecognized character, difficulty, or unexpected dialog appears.

Diagnostic screenshots may be saved in `screenshots/` and can contain in-game nicknames or card images. Check for private content before sharing them in a bug report.

## Pausing and restarting {#pausing-and-restarting}

Progress is saved under `configs/cardgame/`, including the current match in `state.json` and character and difficulty progress in `character.json`. You can normally pause and resume, and the app continues from these files after a restart. When started from the open world or main menu, automatic navigation only reaches the activity entrance; if the Redvine Card Game screen is already open on arrival, navigation leaves the match untouched and the progress files continue to drive the resume.

To start completely over:

1. Stop the task and close ok-spa.
2. Delete `configs/cardgame/state.json` and `configs/cardgame/character.json`.
3. Open the app again and start from the initial Redvine Card Game screen.

Do not delete only one of the two files, or match state and character progress may become inconsistent.

## Usage notes

- Rewards are skipped and travel passes are preserved by default. Whether to claim is your choice.
- Automatic play chooses actions from the visible cards and a strategy score. Multi-step simulation relies only on visible information and sampled unknown draws, so it does not guarantee a win in every round or completion of every character.
- Game updates may require adapting card recognition, UI handling, or strategy. If the task stops, review where it stopped, along with any screenshot and log, before retrying.
