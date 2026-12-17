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
