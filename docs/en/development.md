# Development and Release

This guide is for contributors who want to run from source, modify tasks, adjust templates, or publish releases. If you only want to use ok-spa, start with [Quick Start](getting-started.md).

The project uses Python 3.12, ok-script 3 (`ok-script==3.0.23`), and a PySide6 desktop UI. It is licensed under AGPL-3.0-or-later.

## Project layout

| Path | Contents |
| --- | --- |
| `src/config.py` | App defaults, task registration, and trigger branches |
| `src/tasks/` | One-time tasks and background trigger tasks |
| `src/` | Vision, input, estate flow, template groups, updates, diagnostics, and related modules |
| `assets/` | Combat, Coffee Workshop, Redvine Card Game, activity navigation, and shared template assets |
| `tests/` | Offline unit and task tests, plus samples under `images/` and `fixtures/` |
| `tools/` | Check scripts and the MCP debugging client |
| `i18n/` | Gettext catalogs for `zh_CN` and `en_US` |
| `docs/` | Chinese and English documentation sources built with MkDocs |
| `.github/workflows/` | Test, packaging, release, and optional upload workflows |

## Running locally

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt --no-deps
.\.venv\Scripts\python.exe main_debug.py
```

`.venv/`, `logs/`, `configs/`, `screenshots/`, `cache/`, `site/`, and build output are local runtime artifacts and should not be committed.

## Tasks and settings

- One-time tasks run manually and subclass `BaseTask`. Place them under `src/tasks/` by activity and register them in `onetime_tasks` in `src/config.py`. Periodic background tasks subclass `TriggerTask` and register in `trigger_tasks`; combat assistance uses its own `trigger_branch`.
- Store task setting defaults in the task class's `default_config` and help text in `config_description`. Task names, prompts, and option labels are provided through gettext.
- Adding a task or changing task registration or configuration structure requires an app restart to appear in the UI. When only changing task Python logic, the module can be reloaded during development.
- User documentation describes observable behavior and settings users can change. Template names, feature-point coordinates, test helper names, and details from a particular debugging session belong in source comments or development notes. If a technical detail affects usage, express it in terms of what users can see and do.

## Templates and visual assets {#templates-and-visual-assets}

`assets/battle/` holds templates for Simplified Combat, resolve, and dodge. `assets/coffee/` and `assets/cardgame/` hold assets for those activities. `assets/navigation/templates/` holds the 1920×1080 activity-navigation patches for Coffee Workshop and Redvine Card Game, and `assets/templates/` holds shared templates for login, story skip, clues, and similar UI.

- Develop, capture, calibrate, and test with real **16:9** screens. Prefer collecting at 2304×1296, while supporting common resolutions such as 1920×1080 and client areas down to 1280×720. Never stretch a 16:10 screenshot and treat it as a 16:9 sample.
- 16:10 templates are kept only for legacy compatibility. Treat old 16:10 templates as not yet adapted to 16:9 until they are recaptured and recalibrated.
- Groups on the Templates page organize multiple appearance samples or captures for different purposes, such as variants of one clue icon. Groups are stored in `ok_templates/template_groups.json`; they do not change source template images or COCO annotations, and do not mean that any new screenshot will be recognized.
- After changing recognition rules, test positive samples, appearance variants, occlusion, loss of focus, and non-matching screens to confirm there are no false triggers on ordinary UI.
- Fixed screenshot templates go through `src/template_vision.py`: ordinary color matching with the original template and threshold runs first and returns any hit unchanged. Only a miss falls back to grayscale high-pass contour evidence, searching a narrow 0.9–1.1 scale range. Feature-template lookups enter through `RobustFeatureMixin`; custom preprocessing, masks, inline templates, and non-default matching methods keep ok-script's original flow. Coffee Workshop localization reuses that grayscale fallback. Card-rank scoring first runs raw template correlation on the binary glyph and, on low scores, the existing binary difference-based robust scoring. Only if the score is still below the acceptance threshold does it make one bounded original-grayscale retry over a small brightness and scale range; the result is accepted only when it scores high and clearly leads the runner-up. This fallback does not change templates or relax final confidence, and dim, washed-out, or low-contrast hands must still pass the existing `rank_conf` / `suit_conf` checks. `src/battle_vision.py` already has its own robust matcher and is left separate. Reuse these adapters for new templates or recognition entry points, and cover original-path hits, scaled/brightness-degraded hits, and negative samples in tests.

### Windows screen capture compatibility {#screen-capture-compatibility}

At startup, before ok-script initializes, ok-spa checks screen-capture support. On Windows 10 version 2004 (build 19041) and newer, if the WinRT `GraphicsCaptureItem` interface that ok-script needs is available, ok-spa lets ok-script treat WGC (Windows Graphics Capture) as available. On older systems, or when the interface is unavailable or activation fails, ok-script's original availability check and capture fallback remain in place; no installed ok-script files are changed. The ok-script capture backend still decides whether WGC, BitBlt, or another method is selected, and stable frame capture also depends on the graphics driver, game window mode, and interactive desktop session. If you have capture problems, note the Windows version, window mode, and capture backend from the log.

## Checks and tests

```powershell
.\.venv\Scripts\python.exe run_tests.py
.\.venv\Scripts\python.exe .agents\skills\ok-script-i18n\scripts\task_i18n_helper.py check --i18n i18n
.\.venv\Scripts\python.exe -m mkdocs build --strict
```

`tools/check.py` runs these checks together. Tests must run offline:

- Use `TaskTestCase` with real screenshots from `tests/images/`; replace input, frame sources, OCR, and waits with mocks or fakes.
- Never send real game keyboard or mouse input from a unit test, and do not depend on a running game.
- For claim, resource-spending, and recovery logic, cover at least success, timeout, mismatched readings, task pause or invalid window, repeated runs, and background interaction that does not require the foreground but still respects actual foreground user input.
- Vision and input checks should verify screen conditions, cooldowns, key release, and resuming execution rather than assuming a frame rate or fixed timing.
- Claiming tasks share two safety layers. `src/input_guard.py` checks read-only before every input that the task has not been stopped, the game window is valid, and the executor is not paused. When the game is actually in the foreground, it also checks that the user is not physically holding a modifier key or mouse button. If any check cannot be confirmed, input is refused. `src/action_journal.py` and `src/action_gateway.py` durably record the intent to claim before the click and clear it only after the screen shows the expected receipt; a crash, timeout, or ambiguous reading keeps the record and blocks the next claim. City Estate uses `configs/estate-guard.json`; the Daily Tasks reward sections use `configs/daily-guard.json`, and Auto Training uses `configs/training-guard.json` for charges and settlement. New claim entry points should reuse these layers instead of implementing their own retries.
- `tests/TestSyntheticWindow.py` paints synthetic interfaces on an offscreen Qt canvas in code and feeds them to the real readers, checking the "render → capture → recognize" chain without a game window. Synthetic samples only complement real screenshots and never replace live verification. `tests/TestInputGuard.py` and `tests/TestDailyClaimGuard.py` cover held user input, focus loss, corrupt guard files, and repeated runs.
- Screenshot privacy lives in `src/screenshot_privacy.py`: the default-on `Mask Private Info in Screenshots` switch and `Screenshot Privacy Regions` control copies saved to disk and images sent by notifications. It wraps `Screenshot.to_pil_image` and `NotificationManager._send`, reads live global settings, and never changes the raw recognition frame or touches template capture. Template capture needs raw pixels, because mosaic there would corrupt the matching asset; the settings help therefore warns users not to share unmasked templates. Do not put masking in the capture path, and do not describe logs or reports as redacted. The mask arguments of `tools/diagnose_screenshot.py` are a separate path. `tests/TestScreenshotPrivacy.py` covers default regions, disabling and corrupt-setting fallback, an unchanged source image, and notifications; `tests/TestWgcCompat.py` covers the build threshold, interface probe, and installation. Template/screenshot tests do not need a live game window.

### Offline screenshot diagnosis {#offline-screenshot-diagnosis}

To see why a screenshot was judged unusable, or to inspect the interface state without starting the game, use the offline diagnosis tool:

```powershell
.\.venv\Scripts\python.exe tools\diagnose_screenshot.py screenshot.png
.\.venv\Scripts\python.exe tools\diagnose_screenshot.py shot.png --mask uid --mask chat --mask 0.0,0.0,0.2,0.1 --out reports/screenshot-diagnosis
```

The tool only reads local images; it does not capture the screen, send input, run OCR, or modify the source image. It writes a masked preview and a JSON report to the output directory (default `reports/screenshot-diagnosis/<file name>/`, which is git-ignored); exit code `0` means the frame is usable, `2` means it is unusable or could not be read, and the report is still written. The `uid` region is masked by default; repeat `--mask` to add `chat`, `minimap`, `topbar`, or a relative rectangle, and use `--no-mask` only when the image is known to contain no private data. Never paste original screenshots containing UID, chat, or nicknames directly into a public issue.

## Debugging with MCP

Source runs enable the built-in MCP server by default; release packages disable it by default. It listens only on `127.0.0.1`. For each launch, the port and a one-time bearer token are written to `logs/mcp/connections/<pid>-<port>.json`; the port can be changed in the main configuration. MCP can read frames, execute code, and send input, so never share its token or connection file with anyone you do not trust.

A wrapper client is included:

```powershell
.\.venv\Scripts\python.exe tools\mcp_call.py servers
.\.venv\Scripts\python.exe tools\mcp_call.py tools
.\.venv\Scripts\python.exe tools\mcp_call.py tasks
.\.venv\Scripts\python.exe tools\mcp_call.py call screenshot
'{"source": "(self.width, self.height)"}' | .\.venv\Scripts\python.exe tools\mcp_call.py call run_code -
'{"task_ids": ["src.tasks.AutoEstateTask.AutoEstateTask"]}' | .\.venv\Scripts\python.exe tools\mcp_call.py call reload_tasks -
.\.venv\Scripts\python.exe tools\mcp_call.py wait <run_id>
```

Key points:

- Windows PowerShell 5.1 may strip quotes from inline JSON passed to native executables. Pass JSON for tool calls on standard input, or write it to a UTF-8 file and use `@args.json`. Calls without arguments, such as `screenshot`, can omit it.
- `run_code` takes module-level `source`; do not write a top-level `return`. The final expression is the result. `self` is a fresh task instance, so changing `self.config` affects only that call. Asynchronous methods such as `ocr()` must be awaited.
- `reload_tasks` takes the full task IDs printed by `tasks` (`module.Class`), not short class names. New task registrations or configuration-shape changes still require an app restart.
- While any one-time or trigger task is enabled, queued, or running, a new MCP `run_task`, `run_code`, or `reload_tasks` call reports that the executor is busy. It will not stop the task, pause trigger tasks, or switch the game window; turn off the automatic task switches in the UI first. Code execution is available only after automatic tasks are off, and preparing or running an MCP probe will not launch, restore, or foreground the game window. Only one run can execute at a time. `stop_task` ends the current MCP run; `exit_process` exits the whole app and closes its window, so use it with care.
- Use `screenshot` for a raw frame. For full logs, read the `run.log` at the `log_path` returned by `get_run_status`. Do not operate the same window through desktop automation while MCP calls are running.
- Real WGC screen capture and the default Pynput/PyDirect foreground input need a normal user's interactive desktop session, with the game in the foreground while running tasks. Experimental `PostMessage` input needs the same session but must not be used for training category tabs or Auto Battle. Restricted sandboxes, low-privilege child processes, and headless CI cannot validate real mouse and keyboard input.
- Prefer the built-in MCP for debugging and verification instead of creating separate scripts that launch `init_ok` directly.

## Localization and documentation

When changing task names, setting descriptions, or user-facing text, update both `i18n/zh_CN/LC_MESSAGES/ok.po` and `i18n/en_US/LC_MESSAGES/ok.po`, then regenerate the corresponding `ok.mo` files. Check for missing entries with:

```powershell
.\.venv\Scripts\python.exe .agents\skills\ok-script-i18n\scripts\task_i18n_helper.py check --i18n i18n
```

Task classes, logs, and saved reports use English as their stable canonical text; do not rewrite config keys, option values, or internal states just for display. `src/task_ui_i18n.py` translates the Simplified Chinese interface at the presentation layer: startup installs a Qt translator limited to the task `app` context, tasks use `LocalizedTaskMixin` to translate validation results only at the UI boundary, and the module's rules handle dynamic notifications absent from the catalog. The English interface keeps the source text. New tasks must keep inheriting a base class with this mixin; when adding visible text, update both gettext catalogs and add cases to `tests/TestTaskUiI18n.py` for dynamic notifications that interpolate values or exception types.

Documentation changes must update `README.md`, `README_en.md`, `docs/*.md`, and `docs/en/*.md` together. Check `docs/mkdocs.yml` when navigation changes. Finish with a strict build to catch broken links, missing anchors, or pages updated in only one language:

```powershell
.\.venv\Scripts\python.exe -m mkdocs build --strict
```

## Packaging, updates, and release

- `pyappify.yml` defines the standalone Windows package, bundled Python, icons, and the GitHub Releases and MirrorChyan update sources. `pyappify` is a runtime component, not a local packaging CLI; `python -m pyappify` is not supported.
- Self-updating installers must be built from a Git source: every profile in `pyappify.yml` needs a public HTTPS `git_url` matching its `update.sources` (in this repository, `https://github.com/yiboTvT/ok-spa.git`), and the packaging step in `.github/workflows/build.yml` must keep `use_git_url: true`. Do not omit `git_url` or set `use_git_url: false`: the action then packages a local single-commit snapshot, removes its `origin`, and clears `git_url` in `app.json`. That installer can only see the version bundled at build time, so both launcher and in-app updates stop working. `package_update: true` provides the `pyappify-package.json` package-update path for full archives and the new HTTP setup, but it cannot repair an offline Git snapshot installed by an old setup. Existing installers will not receive the packaging fix automatically and require a one-time manual install of a fixed package.
- Version naming: stable tags use `vX.Y` (three-part `vX.Y.Z` is also accepted), for example `v0.15`. Test builds after a stable release keep the same base version and only append `betaN`: `v0.15beta1`, `v0.15beta2`, with the number always increasing. The next stable release increments the last component (`v0.15` → `v0.16`). The workflow marks `betaN` tags as GitHub Pre-releases, so ordinary auto-updates only receive stable releases; at startup the client also fixes PyAppify's test-version comparison and ordering so the update card treats them as newer test builds of that same stable version when test versions are enabled. Legacy tags such as `v0.1.4-beta.1` remain historical only.
- Pushing a `v*` tag starts `.github/workflows/build.yml`, which runs tests and packages with the pinned `ok-oldking/pyappify-action@b5cdc88a19d855e43e60810f1d93e1638f991323` (`version: v2.0.1`). The packaging step sets `build_setup: true`, `package_update: true`, and `use_git_url: true`, producing the original Git setup, an HTTP setup whose name includes `-http-update`, the full ZIP, and update metadata. The HTTP setup records dependencies and update metadata in `pyappify-package.json` and fetches dependencies and updates over HTTP without requiring Git or pip on the user's computer. The two setups have different shortcuts and uninstall entries and must be installed in separate folders. Source runs never self-update.
- After packaging and before generating incremental patches, the workflow runs `python test_http_setup.py pyappify_dist`. The script confirms that the original Git setup contains a Git repository and pip, then checks that the HTTP setup has no Git repository, has the required entry files and update sources, matches the full ZIP's package manifest, and has matching file hashes. With administrator rights it also launches the installed probe entry to verify the version, profile, package-update mode, and update sources. In a non-administrator environment it still checks the package contents but skips the launch probe.
- After packaging, the workflow runs `tools/build_incremental_updates.py`. It reads the file manifest inside the new full archive, finds up to 10 recent usable releases through the GitHub API, and range-reads only the manifest inside each older full archive. It then builds `*-patch-<new>-from-<old>.zip` for each old release. A patch contains only added and modified files plus `changes.json`; if it would not be smaller than the full archive, no patch is written for that version. The generated patches and their checksums are added to the update index as `deltas` and published with the Release.
- Before the release step, the workflow runs `tools/verify_release.py --dist pyappify_dist --index pyappify_dist/ok-spa-win32-Global-update.json --expect-version "<tag>"` against the exact artifacts that are about to be uploaded. It checks that the update index and embedded manifests share the tagged version, that the full archive and every patch match the index size and SHA-256, that archives are readable and every listed file matches its content hash, that no local artefacts such as `configs/`, `logs/`, `reports/`, `screenshots/`, `cache/`, or `site/` were packaged, and that every patch is actually smaller than the full archive. A failure stops the workflow at that step so nothing is released. The same command can check a local `pyappify_dist/` build.
- The existing PyAppify updater prefers a `deltas` patch whose `from` matches the installed package manifest, verifies its SHA-256 and base files, and replaces only the changed files. A failed check or a missing matching patch falls back to ranged or full updates automatically. Older releases without patch entries still update normally, so the desktop client needs no separate updater. `GitHub Mirror` also applies to patch downloads.
- Before a release, confirm there is a real version change and downloadable Release assets. Do not fabricate version numbers or create tags casually.
- If GitHub downloads are slow, users can configure GitHub Mirror on the About page; checking the version list still contacts `api.github.com`. The setting is stored in `configs/update_mirror.json` and can also be set with the `OK_SPA_UPDATE_MIRROR` environment variable.
- For source runs, `src/dev_update_source.py` provides the same update-source inspection flow. Only when `pyappify.is_package_install()` is false, it adapts the release package's update-source picker, MirrorChyan CDK validation/storage, and version-list query to a source checkout. The choice is stored in `configs/dev_update_source.json` and can be overridden with `PYAPPIFY_UPDATE_SOURCE=mirrorchyan` and `PYAPPIFY_MIRRORCHYAN_CDK`. MirrorChyan version queries use the same `rid: yiboTvT_ok-spa` and `os: win` as `pyappify.yml`, carry no CDK, and consume no daily downloads; a failed query falls back to the GitHub list just like a release package. This adapter bypasses only the UI's source-mode gate: it never pretends to be an installed package or replaces `update_to_version`, so source upgrades still use the original Git update flow and never download or apply a release package. Unauthenticated release notes from the CDN may be only a placeholder; never commit local configuration containing a CDK.
- Before a release, configure the Actions secret `MirrorChyanUploadToken` in the upstream repository. After the Release assets are uploaded, the build workflow dispatches the upload jobs, syncing the recommended HTTP setup (`win/x64`) and the full ZIP (`win`, with `arch` left blank) to MirrorChyan project `yiboTvT_ok-spa`. In-app updates use the ZIP, while patches and the update index stay on GitHub. The end of the Release body includes a source-tagged MirrorChyan link. `MirrorChyan/release-note-action` syncs release notes from the Release body; editing the body triggers the workflow's `release` `edited` event, or the workflow can be started manually, while the app's version request without a CDK may receive placeholder content.
- When GitHub pushes are restricted, use `gh api` or equivalent authenticated methods. Never rewrite commit history or expose credentials to work around it.

## Before committing

Make sure `git status` contains only the intended source, test, localization, and documentation changes, with no runtime artifacts or private configuration. Run `tools/check.py` or the three checks above, and verify that the Chinese and English user guides say the same thing. The full license is in [`LICENSE`](https://github.com/yiboTvT/ok-spa/blob/main/LICENSE); third-party sources and original licenses are under [`third_party/`](https://github.com/yiboTvT/ok-spa/tree/main/third_party).
