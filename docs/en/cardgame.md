# Redvine Card Game

Redvine Card Game recognizes the cards in your hand and the current board, then chooses plays, discards, and in-game shop trades. It also handles settlement and character changes.

Start the task from the open world or main menu and it navigates to the Redvine Card Game entrance; if you are already on the play screen, it starts directly and resumes existing match progress. It does not unlock the activity or buy extra attempts for you.

## Selling Informants and Wax Seals (English client)

Both options are on by default and use only Insider Info, the currency of the match. They follow the rules of [Silver Palace Bureau](https://github.com/MurasakiYou/silver-palace-bureau) (MIT) and are **not yet tried in the live game**, so watch the first match.

- **Sell Weaker Informants:** with all slots full, the task scores the same sampled hands with and without each offered card. Only when the offer is clearly stronger, and its price can be paid before the sale, it opens the weakest card, checks its name in the tooltip, clicks Sell and buys the offer. At most two swaps per shop. Informants with Fate, unknown ones, and those whose effect the task cannot calculate are never sold.
- **Use Wax Seals:** buys Data Leak (and uses it at once in the shop), Ascension, Empowerment, Offering, Deterrence, Affectation and Ingratiation when they are worth the price. At the table the seal goes on cards of the best play, and the bonus is counted from then on. Decay, Alchemy, Transformation, Chains, Disappearance, Opportunity and the seals that change a suit are not bought.
- If the seal, the chosen cards, or the button cannot be read, the task presses Cancel, keeps the seal, and tries again next round; after three failures it leaves seals alone for the rest of the match.
- With both options off, the task advances without shopping when all slots are full, as before. Lagers are not bought with full slots.

## Before starting

- On the English client, start the task on the character page (it clicks Challenge, then Begin for the difficulty the game has selected) or at the table with your cards in view. In the shop between rounds it buys Lagers and Informants whose English effect text it knows (in-match currency only), clicks Next Round, and follows "Press anywhere to continue". A-2-3-4-5 counts as a Straight, with the Ace still worth 11. A card that needs Straights or hand upgrades is bought only when they fit the current build. Crown of Credibility is scored as 2 x the levels of all nine hands together, level 1 included, so it is worth +18 Integrity before any upgrade; it is still bought only after one. If the score on screen differs from the calculated one, the log notes `得分与计算不符` with the cards held. After such a difference, or when the match was started by hand, the task clicks each held Informant in the next shop and reads its effect and counter from the tooltip; if one cannot be read twice alike, the old list stays. This was built from guide data and a shop screenshot and is not yet tried live. At the end it clicks Exit, never Try Again, and goes on with the next level. With `Claim Rewards` on it first claims all chests the game offers (5 Free Time each; 30 to 40 in total so far, depending on the level). Click through other pages yourself; the task clicks nothing there and continues at the next table.
- For the full run, the game uses Simplified Chinese UI, a resolution of at least 1280×720, and a 16:9 picture. Its window must be displayed normally, not minimized or fully covered.
- You have finished the tutorial; you can start from the open world or main menu, or already be on the Redvine Card Game hand screen with cards, target score, shop, and reward buttons displaying normally.
- Do not use the mouse or keyboard while the task runs, and do not run another one-time task at the same time.
- Check the reward setting: `Claim Rewards` is off by default. A run then skips rewards and **does not spend 5 travel passes**. Only when you turn it on does each reward claim cost 5 travel passes.

## Automatic navigation

- When started in the open world, the task opens the main menu, City Trends, and the activity hub as confirmed by the screen, selects Redvine Card Game, fast-travels, and walks up to the entrance. Walking holds `W` for tiered durations of 0.12, 0.22, and 0.36 seconds: it starts with two short steps, then lengthens by one tier after every two steps while the target stays visible. Every release is followed by fresh recognition, walking stops as soon as the interaction prompt is confirmed, and losing the target or taking another action resets to the shortest tier. It presses `F` to enter only after the interaction prompt is confirmed.
- If the task starts on the Redvine Card Game screen, it begins directly without sending navigation input or clearing existing progress; the existing `state.json` and `character.json` resume logic takes over.
- Every click or key press checks that the current page and next step match a known transition. Navigation stops and reports the reason if the page is unrecognized, the interaction prompt does not appear, templates are incomplete, the step or time limit is reached, or the activity screen still cannot be confirmed after arrival. It does not click blindly.
- Navigation never buys extra attempts and does not change the `Claim Rewards` setting.

## What it handles automatically

- **Plays and discards:** reads the rank, suit, and count of your cards (supporting 11/12-card hands and checking raised selections and the current selected state), then chooses a legal play or discard based on the current position. The strategy uses enhanced scoring and multi-step simulation synced with upstream v1.0.14: it samples unknown future draws and compares candidate routes in paired trials, preferring to save plays or grow "双射之冠" / "饱和集" when simulated win rates are close. With two plays left and no discard needed, it looks for a combination that reaches the target within those two plays instead of only maximizing the first play. If a key reading is uncertain, it stops rather than guessing. For a dim, washed-out, or low-contrast rank glyph, the recognizer first retries once against the original grayscale frame; if it still cannot confirm the card reliably, it does not play. Suits are first identified by the original high-saturation colour vote. When a low-saturation icon does not reach that threshold, a conservative fallback checks the leading colour-difference mask and its share among relaxed-hue pixels; without enough evidence the suit stays uncertain.

A single low-confidence read is treated as possible brief screen variation and rechecked within a window of about 6 seconds. Only when repeated reads still fail is one error recorded, together with the diagnostic screenshot and each card's readings at that moment. A later retry performs the whole confirmation window again instead of failing immediately because an earlier attempt was not recovered. Hands that truly remain unreadable still stop the task at the error limit instead of continuing with guessed readings.
- **Rounds and retries:** checks the target score, settlement state, and character progress after a play. It retries a lost round up to the configured limit and switches characters or difficulty as progress advances.
- **Campaign mode** rechecks the continue prompt, Challenge or Start button after a transition before acting. A new difficulty announcement alone does not trigger a click.
- **In-game shop:** trades for or refreshes cards using resources earned in the game, checking prices against resource changes. Every card or lager must be confirmed by both its shop name and the description of the same offer (including near-shape character correction); unconfirmed offers are not bought, and a refresh must read the same plausible balance twice. When upgrading a "拉格" (lager), it prioritizes the two hand types you have played most recently; when there is not enough history, it defaults to "成对" and "双发". It never tops up paid currency or buys stamina.
- **Avoids special choices:** it never selects "Redvine's End". If it encounters an option it cannot continue safely, a lack of resources, or a refill prompt, it cancels and stops.

The task polls more frequently and continues as soon as a change is confirmed: after selecting a card it checks the actual raised state, after a play or discard it checks the remaining-count change or an explicit page marker, and between rounds, at the shop's Next Round button, and after victory it proceeds once the page has changed. Recognizer results are reused within the same captured frame, and rank templates load only once, avoiding repeated work on an unchanged screen. Hands and balances still require two matching reads, and purchases or refreshes must still show the expected balance. After a play or discard, confirmation keeps polling until the new count or a clearly different page is readable; a button or marker that is briefly unreadable or a page that has not changed is never treated as success. Polling runs normally for about the first 10 seconds after a play (about 3 seconds for a discard). If the result is still unconfirmed, the task switches to low-frequency observation about once per second and logs a notice. Waiting longer than 60 seconds only logs a warning: it never stops or disables the task and never clicks play or discard again. Pausing or stopping the task still takes effect immediately, and a slow settlement resumes as soon as it is confirmed.

The task interacts with the game only through ordinary mouse and keyboard input. It does not read or modify game memory or account data. It sends real foreground input by default, so keep the game in the foreground while the task runs. To keep using the PC while cards are played in the background, switch the capture method in the run bar's connection settings to **ChildSession**, which runs the game in a separate Windows child session; see "Background operation in a child session" in [Settings and Configuration](configuration.md).

## Settings

| Option | Default | Description |
| --- | --- | --- |
| `Claim Rewards` | Off | When off, reward settlement is skipped and no travel passes are spent. When on, each claim costs 5 travel passes, and the task stops if passes or stamina run out |
| `Sell Weaker Informants` | On | English client. Swaps a weaker Informant for a clearly stronger offer when all slots are full |
| `Use Wax Seals` | On | English client. Buys and uses the Wax Seals listed above |
| `Play at 2x Speed` | On | Clicks the speed button at the top left of the table when it shows 1.0x. The game keeps the speed, and turning the option off does not switch it back. If the button cannot be read, play goes on at the current speed. Not yet tried live |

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
