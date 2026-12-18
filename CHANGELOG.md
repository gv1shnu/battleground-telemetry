# Changelog

## 0.1.0-dev.2 — unreleased

Switch the analytics surface to Apache Superset, provision four authenticated dashboards, and enable authorized local Docker verification. Runtime validation results are recorded in STATUS.md and docs/acceptance.md.

Add an optional 2D arena engine (`ENGINE=arena`) with loot, walls, a shrinking zone and rule-based bots, a static replay viewer (`site/arena/`), and CSV export (`python -m simulator.replay`). Damage reconciliation now allows the winner to carry up to 99 damage. See docs/arena.md.

Add a README showcase with dashboard screenshots and measured results, plus a GitHub Pages project page (`site/`, deployed by `.github/workflows/pages.yml`).

## 0.1.0-dev.1 — unreleased

Initial implementation of the synthetic telemetry platform. Cloud end-to-end validation and Tableau authoring remain release gates. No release tag has been created.
