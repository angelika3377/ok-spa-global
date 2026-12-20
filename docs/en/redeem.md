# Auto Redeem Codes

**Auto Redeem Codes** is a manual task: when you start it, the script operates the in-game redemption screen, enters each code, and submits it. It does not run in the background and never asks for your game account or password.

!!! info "Scope"
    This task is currently calibrated only for the **Simplified Chinese UI**, a **16:9 foreground game window** (such as 1920×1080), and the current visual layout of the Silver Palace redemption screen. A game UI update may require recalibration.

## Where codes come from {#sources}

Codes are merged in the following order, converted to uppercase, and deduplicated:

1. **China-server online codes**: `Fetch Online Codes` is enabled by default. Before starting, the task reads the codes currently listed under the “兑换码：” heading in the body of the continuously updated 9game [Silver Palace redeem-code roundup](https://www.9game.cn/baiyinzhicheng/12278924.html).
2. **Built-in codes**: `SP777`, `SP888`, `SP1214`, `SILVERPALACE1214`.
3. **Custom codes**: fill in `Custom Codes` in the task configuration. It is empty by default and can be edited at any time.

The 9game post is a third-party guide source for the China server, not an official game API. The post says it is continuously updated, but its structure, contents, and codes can change or expire. The task reads only the code list in the article body, not comments or page scripts. If fetching fails, times out, or yields no recognized code, the task still runs with the built-in and custom codes.

Separate several custom codes with commas, semicolons, or spaces. Each code must be 4–32 letters or digits. Input is converted to uppercase and deduplicated. For example:

```text
SP777, mycode2026; ANOTHERCODE
```

## Before starting

- Set the game to **Simplified Chinese** and keep the game window visible in a 16:9 aspect ratio.
- Start **Auto Redeem Codes** manually from the task list. The task first presses `Esc` to return to a recognized screen, then clicks **Settings > Account > Redemption Code** in order. It can also continue from the main menu or an already open redemption screen.
- The task uses real foreground keyboard and mouse input and moves the pointer. **Do not use the keyboard or mouse while it is running.** Other enabled tasks are paused by the framework for the duration and resume afterwards.

## What it does

1. Fetches the China-server codes listed online, then merges them with the four built-in codes and your custom codes, removing duplicates.
2. Opens the redemption screen and handles each code in order.
3. For each code: clicks the input field, presses `Ctrl+A`, presses `Backspace`, and types the code.
4. Uses OCR to verify that the field text matches the target code. It makes at most two attempts (one retry after a mismatch), then skips the code. **It never clicks Confirm with text that failed verification.**
5. Before clicking Confirm, it captures a fresh frame and checks both the field and the Confirm button again. It clicks Confirm only once per code, with no rapid repeated clicks.
6. Waits for and classifies the game's feedback, then continues with the next code. An already-used, invalid, failed, busy, or unconfirmed result for one code does not stop the remaining codes.

The game delivers rewards through **in-game mail**. This task only submits codes and reads the submission feedback; it does not open or claim mail, and it does not verify that a reward actually arrived.

## Result classification

| Result | Evidence |
| --- | --- |
| Success | An explicit recognized “redeemed successfully” message |
| Already used | Wording such as “already used”, “already redeemed”, or “cannot be redeemed again” |
| Invalid or expired | Wording such as “invalid”, “does not exist”, “expired”, or “no longer valid” |
| Busy | Wording such as “try again later”, “server busy”, “activity has not started”, or “network error” |
| Failed | An explicit generic redemption-failure message with no more specific reason |
| Unconfirmed | No recognized feedback within the result wait, or the redemption screen disappeared while waiting; never counted as success |
| Skipped | Field verification failed, Confirm was unavailable, or the code format was invalid |

**A code is reported as successful only when the game explicitly shows a recognized success message.** At the end, the task reports overall success only when every submitted code was successful or already used and no code was invalid, expired, busy, failed, unconfirmed, or skipped. Already-used codes are recorded as such and never counted as new successes; on a later run they are submitted again and the game reports them as already used. The final summary lists successes, already-used codes, and every other outcome so you can see which codes to retry or replace later.

## Settings

| Setting | Default | Description |
| --- | --- | --- |
| `Fetch Online Codes` | On | Reads the codes currently listed in the 9game China-server roundup post before starting. When off, only built-in and custom codes are used |
| `Custom Codes` | Empty | Extra codes to redeem. Separate with commas, semicolons, or spaces; each must be 4–32 letters or digits. Input is uppercased and deduplicated |

The task detail page keeps the task introduction visible below the task name, with the task's settings directly underneath. Field explanations stay collapsed by default: hover over the small question-mark icon beside a field heading to open that field's explanation card.

## Limitations and safety notes

- Only the Simplified Chinese UI is calibrated. Other UI languages, unusual window aspect ratios, or a redesigned screen may break navigation or recognition.
- The task only reads a public code post. It does not read the clipboard, store account credentials, or send game-account information to any third-party site.
- Online and built-in codes can expire. “Already used” means the code was already redeemed on the current account; it is not a script failure.
- The task skips text it cannot verify and does not blindly click Confirm. If navigation fails or the redemption screen is left, it stops submitting and reports the reason.
