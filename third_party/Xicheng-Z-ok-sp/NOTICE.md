# Xicheng-Z/ok-sp reference notice

The open-world / main-menu navigation rules in `src/activity_nav.py` and the 51
navigation template patches in `assets/navigation/templates/` were adapted from:

- Repository: https://github.com/Xicheng-Z/ok-sp
- Reference commit: `bf1e9e77b8e98e93c4238065738bd539c2ea8e55` (v0.0.28)
- Upstream modules: `src/daily_flow/modules/activity_nav.py`, `pc_ui.py`,
  `coffee_nav.py`, and `vine_nav.py`
- Upstream asset sources: `assets/templates/sp_auto_*.png`

The upstream repository states in its `THIRD_PARTY.md` that the repository is
publicly visible without a separate project-wide open-source license and that
the rights of third-party works and their applicable licenses remain with their
respective holders. The referenced navigation templates are game UI patches;
their rights remain with the respective rights holders. Only the navigation
patches needed by the two integrated tasks were copied here, not the upstream
project's full template set, application icon, or game artwork.

The navigation implementation was adapted to ok-spa's foreground guard,
1920×1080 reference frames, existing Coffee Workshop / Redvine Card Game
drivers, and resume behavior. The upstream rules are not presented as being
covered by ok-spa's AGPL-3.0-or-later license.

## Royal Equestrian Tournament

The steering in src/riding_steering.py and the HUD matching in src/riding.py
adapt [riding.py by Xicheng-Z and contributors](https://github.com/Xicheng-Z/ok-sp/blob/ab254a6da7b27aad7bba234e81be4ef30bef4144/src/daily_flow/modules/riding.py)
for English menu recognition and guarded keyboard input. This revision includes
the [AGPL-3.0 license](https://github.com/Xicheng-Z/ok-sp/blob/ab254a6da7b27aad7bba234e81be4ef30bef4144/LICENSE).
The six HUD crops in assets/riding come from the same revision's
assets/templates/sp_auto_ride_* files. Game UI rights remain with their respective owners.

## Finisher ring and F quick-time disc

`src/f_prompt_vision.py` and the hold/tap sequence in
`src/tasks/AutoFPromptTask.py` were adapted from two later commits:

- `9e6f17df9b99158a7a9d6c162bc014afd78583ed`: `src/daily_flow/modules/qte.py`
- `e841c7d31f393cabf1d2637061982bb4138bd7da`: `src/daily_flow/modules/finisher.py`

At these commits the repository has an AGPL-3.0 `LICENSE` for its own code.
`assets/battle/f_keycap_1920x1080.png` is a copy of its template
`assets/templates/sp_auto_ride_nav_key_1920x1080_927_546.png`. It is a game UI
patch, and its rights remain with the respective rights holders.

## Free hotel rewards

`src/hotel/rewards.py` was adapted from `src/daily_flow/modules/hotel_free.py`
at commit `79933a43d43a4dc3643b22079f555eed9e5b9a1d`, also under the repository's AGPL-3.0 `LICENSE`. No upstream
asset was copied for it.

The step order of `src/daily_menu_rewards.py` (Reputation and achievement rewards) follows
`src/daily_flow/modules/menu_rewards.py` of ok-sp, also AGPL-3.0. No templates were copied.
