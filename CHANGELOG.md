# Changelog

All notable user-visible changes are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
the project’s single `VERSION` source.

## [Unreleased]

### Changed

- Documentation tree rebuilt into `user/`, `engineering/`, `adr/` and
  `compliance/` drawers; product docs moved to bilingual `docs/user/{zh-CN,en}/`
  paths with English slugs.
- Legacy governance layer (`DECISIONS.md`, `TASKS.md`, `MANIFEST.md`, metrics
  dashboard and convention docs) frozen under
  `docs/_archive/legacy-governance-2026-11-25/` and marked non-normative.
- Root docs now point to the archive/new drawers instead of carrying the old
  long-form ledgers.

### Added

- `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, `docs/README.md`,
  `docs/adr/`, `docs/compliance/`.
- Development tooling: `pyproject.toml`, pinned `requirements-dev.txt`, Ruff,
  pytest + coverage, a `quality` CI workflow and Dependabot config.
- Rust quality checks: `cargo fmt --check`, `cargo clippy -D warnings`,
  `cargo test`; Rust MSRV raised to 1.89 for the 2024 file-lock API.

### Fixed

- Classic pages: section menus, filter chips and the wizard's choice cards are
  real buttons and work with the keyboard; every control shows a visible focus
  ring. In the goal-first interface, expandable headings now show it too.
- Classic pages: text contrast of status colours (light theme), primary buttons
  (dark theme), hints and the light-theme diff view raised to at least 4.5:1.
- Corrected stale third-party byte counts/hashes in the active compliance
  ledger (the archived `MANIFEST.md` keeps the historical values).
- Explicit `truncate(false)` on the Tauri instance-lock file (no behavior
  change; satisfies `clippy::suspicious_open_options`).
