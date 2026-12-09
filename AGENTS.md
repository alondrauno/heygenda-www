# Instructions for agents and contributors (heygenda-www)

Rules for UI work on the public website (AL1-SPEC-0014 §14). Full policies: heygenda-strategy
`design-system/` (pinned here as `design/`, version in `design/DESIGN_SYSTEM_VERSION`) and `quality/UI-QUALITY-GATE.md`.

1. Read the pinned design system and the requirement you implement before changing anything; capture the before state.
2. Use design tokens only (`var(--…)` from `design/tokens`); no new colors, gradients, fonts or wallpapers. Brand
   colors, fonts, the logo, the wallpaper, the navigation and approved baselines change only with the owner's written
   authorization (`DESIGN-CHANGE-POLICY.md`).
3. Product screenshots are real captures of current builds, paired light and dark, with the mountain wallpaper
   (`tools/capture/`, `tools/screenshots.cjs`); never mockups or edited images.
4. Build and run the actual site, then run the gate on the staged snapshot:
   `git config core.hooksPath .githooks` (once), `npm ci`, `python -I tools/quality_gate.py`.
5. Look at the rendered pages in both themes at real sizes (header, footer, cards, wallpaper, typography, spacing).
   A passing test is not a review. If you cannot inspect images, say so: do not claim it.
6. Never bypass hooks (`--no-verify`), skip or weaken tests, raise tolerances, or replace baselines to hide a
   regression. Fix the cause and run again.
7. Record evidence and blockers honestly in the spec's execution record. Deploy only verified builds to Dev; never
   deploy production without separate owner approval.
