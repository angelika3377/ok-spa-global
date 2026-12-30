# Hotel, Peak Service and Gift Guide

These features for the English game client are adapted from [Silver Palace Bureau](https://github.com/MurasakiYou/silver-palace-bureau) by Murasaki (MIT license, kept in [`third_party`](https://github.com/angelika3377/ok-spa-global/tree/main/third_party/silver-palace-bureau)). Use a 16:9 game window and foreground input. Automation may break the game's rules and put your account at risk.

## Hilbert's Hotel (EN)

Turn on **Auto Battle** (and Auto Dodge / Auto Resolve). Either check in yourself and start the task inside a room, or choose a level under **Check In** and start it in the world, the Esc menu, City Events or the hotel lobby. It starts fights, picks the reward card of the best quality, answers random events with the topmost option, finds the next door and walks through it, up to the last room.

| Option | Default | Meaning |
| --- | --- | --- |
| Check In | Check In Myself | Choose **Tiers of Glory**, **Tiers of Hardship** or **Tiers of Modernity** to let the task go through City Events to the hotel and check in. Inside a room it is skipped. |
| Difficulty | Current | Used when the task checks in: keep the difficulty selected in the game, the lowest, the highest unlocked, or a fixed one from I to V. |
| Avoid Elite Rooms | on | Take an elite door only when there is no other door. |
| Buy in Shops | off | Spend this stay's Hospitality Vouchers. When off, a shop is only closed with `Esc`; nothing is clicked in it. |
| Claim Incentives with Vitality | off | Claim the Check-In Incentives in the last room: 2x, or 1x when Vitality is too low. Vitality is never refilled. |
| Check Out at the End | off | Finish the stay. When off, the task stops in the last room. |
| Retries After a Lost Fight | 0 | 0 to 3. After a lost fight, end that stay (**End and Tally** or **Finish & Check Out**, then **Exit**) and check in again. Needs a level under **Check In**. With 0 the task stops on the page of the lost fight and clicks nothing that ends the stay. |
| Claim Free Weekly Rewards | off | After checking out, go to the hotel lobby and claim what is ready in **Weekly Earnings** and **Points Exchange**. Both are free. Needs **Check Out at the End**. |

Checking in uses the team saved in the hotel. The task never changes the team and never ends an unfinished stay that you left yourself: with no team, a locked difficulty or an unfinished stay it stops and says so. The way into the hotel is adapted from the Chinese-client hotel task of [ok-spa](https://github.com/yiboTvT/ok-spa) and has not been tested in the live English game yet.

The retry follows ok-spa and the weekly rewards follow [ok-sp](https://github.com/Xicheng-Z/ok-sp). Neither has been tested in the live English game. The English pages after a lost fight and of Points Exchange have not been seen yet, so the task may stop there; it then saves a screenshot. A claim is clicked once and counts only after the game shows **Obtained** and the reward is ticked.

If a screen makes no progress, the task stops, shows the reason and saves a screenshot.

Since the update to Silver Palace Bureau 1.6.0 the task walks to a door along its open side, looks for the clerk in a shop room (only with **Buy in Shops**), and walks to the signs of Check Out and the Check-In Incentives in the last room. The optional Vitality chest in elite rooms on the way is left alone. These parts were tested only with made-up pictures, not in the live game.

Both Coffeehouse tasks can also run as [Daily Tasks steps](daily.md#coffee-steps).

## Coffeehouse - Peak Service (EN)

Start in the world or in the Coffeehouse menu. One shift is played by default. Each chest costs 2 Free Time; set **Free Time Reserve** to keep some. Nothing is claimed unless the chest count and the Free Time are read clearly.

## Coffeehouse - Standard Service (EN)

Start in the world or in the Coffeehouse menu. It plays the open stages without coffee beans in order and claims each reward once. A stage starts only when its name, its cost and your Free Time are read clearly, and the reward is claimed only for that same cost. It leaves each result with **Exit** and goes to the next open stage; **Try Again** is never clicked. A failed stage is started again from the list at most twice. Stages that already have beans are not replayed.

## Gift Guide

A searchable page with each character's favourite gifts, Trust and prices in Antique Coins. Personal gifts have no price. **Copy MCP config** copies the definition of a local, read-only server with the same data; the exploration counts it can show come from a file saved by Bureau itself, if there is one.
