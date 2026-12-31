# Goal-first UI (`webui/static/app.html`)

> Active engineering note. Added 2026-12-07.

## Why

The nine-page UI exposed everything at once: four "modes" to choose before doing
anything, the same sidebar sections repeated across pages, and the generated
`mpv.conf` text always on screen. The goal-first page asks one question first —
*what do you want to improve?* — and translates the answer into keys.

It is the **default entry**: `/` in the browser and the Tauri window both open
`app.html`. It is not a rewrite: the old pages stay reachable from the ⋯ menu
("Classic interface" opens the mode chooser, `index.html`), and no write rule
changed.

## Shape

One page, hash routes, no full reloads between screens:

| Route | Screen |
|---|---|
| `#/start` | First run / change target: detected config folders, or a pasted path |
| `#/home` | Six tiles: four goals + Check my config + Keyboard shortcuts |
| `#/goal/<id>` | 2–4 plain choices for one goal (`sharp`, `smooth`, `subs`, `power`) |
| `#/all` | All settings: the option database, searchable, grouped |
| `#/check` | Checkup: `core.conflicts` results, one-click fixes where unambiguous |
| `#/keys` | Shortcuts: press-to-rebind, swap on clash |
| `#/backups` | Backups: what a restore brings back / removes, confirm, restore |

Every screen that writes `mpv.conf` shares one bottom bar: change count,
"View mpv.conf" (a diff drawer) and a single **Save**. After saving, an
**Undo** toast restores the backup that save just made.

## Data and writes

- `GET /api/goals?target=&content=anime|live` → goals, options and
  `fixes`. Definitions live in `core/goals.py` (UI-agnostic, bilingual via `T()`).
  Shader and frame-interpolation choices are resolved against files that
  actually exist in the target, using the same slots as the Basic presets.
  Options whose files are missing are listed with `available: false` and a note,
  never silently swapped.
- Saving uses the existing `POST /api/config/apply` in `merge` mode with
  `source = <target>/mpv.conf`: only touched lines change, a backup is written
  first, the original encoding is kept, `[profile]` sections are untouched.
- Undo and Backups use `POST /api/restore`, which backs up the current file
  before overwriting it.
- Shortcuts use `/api/keys/save`, or `/api/keys/promote` when the active keymap
  is the bundled `input_uosc.conf` (so mpv-lazy updates don't overwrite edits).
- `core.goals.CONFLICT_FIXES` only covers rules whose fix is unambiguous. Other
  rules show the reason and suggestion without a button.

## Look (simple mode)

The goal-first page is the **simple mode**, styled "cinema": near-black ground,
one warm amber accent, a display face for headings, pill-shaped buttons. It
should feel like part of a video player, not a settings form.

- Home: the four goals are the main thing, as wide cards with a small picture of
  the effect. Check my config, Keyboard shortcuts and All settings are secondary
  pill buttons under them.
- Goal page: a before/after picture of the effect on the left, the question and
  choices on the right. The picture is an illustration, labelled as such; it
  never pretends to be the user's video. Below ~900 px wide the picture is hidden
  and the choices take the full width.
- Headings use `--display` (`"Space Grotesk"` if installed, else Bahnschrift,
  which ships with Windows 10+). No font files are bundled or fetched.
- The light theme keeps the same layout with a darker amber for contrast.

## Advanced layout (two-pane, optional)

For people who know what they want, the ⋯ menu has **Two-pane layout
(advanced)**. It is off by default and remembered in `localStorage`
(`mpvcb.layout = "panes"`). Same data, same write path; only the arrangement
changes:

- A sidebar lists the four goals (with a dot when one has a pending change) and
  the tools: Check my config, Keyboard shortcuts, Backups, All settings. There
  is no separate home screen: `#/home` opens the first goal.
- Goal pages drop the illustration and show **What this writes** under the
  choices: each key the picked choice sets, with its current value and the new
  one (keys it comments out are marked as such).
- The mpv.conf diff docks as a right-hand column instead of covering the page.

## Tier mapping (issue #12)

- **Simple mode** = the B layout from PR #8: cinema entry, four goal cards
  with before/after illustrations, secondary pills, one bottom Save + Undo.
- **Advanced mode** = the C layout from PR #9: optional sidebar, "What this
  writes" and a docked mpv.conf diff. Off by default; `mpvcb.layout = "panes"`
  remembers the choice.
- **Full mode** keeps `expert.html`; **Hell mode** keeps `hell.html`.
  Neither page is visually restyled here.
- The mode chooser itself is restyled separately by #13, and German is added
  separately by #14.

## Conventions

- `body[data-shell="app"]` makes `api.js` install only the Tauri window
  controls and theme — no old top nav, status bar or global search.
- All text goes through `I18N.t('app.*')`; zh/en tables are in `i18n.js`,
  German in `i18n-de.js` (load order documented in [`i18n.md`](i18n.md)).
  Option-group names from the database are mapped through `app.grp.*`.
- No emoji in this page; icons are inline stroke SVG.
- `app.scss` and `style.scss` share `webui/src/scss/_tokens.scss` (colour,
  spacing, typography, one dark/light source); the emitted `app.css` and
  `style.css` stay independent at runtime, so old pages are unaffected.
- `api.ts` / `state.ts` / `app.ts` compile to the classic-script filenames in
  `webui/static/`; `.d.ts` files under `webui/src/ts/types/` (notably
  [`i18n-keys.d.ts`](../../webui/src/ts/types/i18n-keys.d.ts)) declare I18N keys,
  the API transport, the Tauri invoke bridge and DOM hooks.

## Folder picker

The start page (`#/start`) has a **Browse…** button next to the typed path.
It opens the system folder dialog through `POST /api/pickdir`.

- **Why the backend opens it:** the shell may not add runtime dependencies
  (AGENTS.md §2), so no `tauri-plugin-dialog` / `rfd`. The Python side must
  stay stdlib-only, and `tkinter.filedialog.askdirectory` is stdlib. It works
  the same in the browser (local server) and in the Tauri window (stdio backend).
- **Why it polls:** the stdio backend answers one request at a time and the
  shell gives up after 120 s. A dialog that blocks a request would freeze every
  other call. So the dialog runs on its own thread. `{"start": true}` opens it.
  Later calls wait up to 0.5 s each and return `{"done": false}` until the user
  picks or cancels. Then they return `{"done": true, "path": "…"}`, with an
  empty path on cancel. Only one dialog is open at a time.
- **If tkinter is missing** (e.g. a Python built without Tk), the route returns
  `ok: false`. The page shows the reason; the typed path still works.
- The chosen path goes through the same check as a typed one (`/api/backups`)
  before it becomes the target.

## Full rebuild: retiring the old pages

The author asked for the whole interface to move into this app (2026-12-12).
Every feature of the old pages becomes a view inside `app.html`. The old pages
stay reachable from **Classic interface** until the new app covers all of
them; the last step removes them.

| Old page | New view | What it must cover |
| --- | --- | --- |
| `basic.html` | goal pages (`#/goal/*`) | already covered: device / content / priority become goals |
| `advanced.html` | `#/shaders` | presets, combos, my presets (save / load / delete / export / import), shader chain (add, remove, reorder), local shader catalog, scan folders, vpy scripts (frame interpolation / upscaling) |
| `expert.html` | `#/all` + `#/uosc` + `#/raw` | keys not in the database (`#/all`, saved with the other changes), my groups (tags), uosc settings; the free-text custom layer and `[profile]` sections move to `#/raw`, because the merge writer only writes keys |
| `hell.html` | `#/raw` | pick a file in the target, edit as text with option autocomplete, save with backup |
| `analyze.html` | `#/report` | per-item report, conflicts, include chain, profiles, add comments (annotate), tidy duplicate blocks, load a file from disk |
| `keys.html` | `#/keys` | already covered |
| `downloads.html` | `#/downloads` | one-click mpv-lazy install, scripts and fonts by category, progress, remove, link check |
| `guide.html` | `#/guide/<doc>` | render the guide / credits documents |
| `index.html` | — | mode picker; removed with the others |

### Structure

`app.js` stays the core: state, router, write path (`pending()` → `/api/config/apply`),
drawer, footer, toast. Each new view is its own file (`app-<view>.js`, loaded
after `app.js`) and registers through `window.APPX`:

- `APPX.view(name, { render, load, cls, acts, input, foot, tool, noTarget })` adds a route.
  `noTarget: true` lets it open before a folder is chosen (`#/downloads`, `#/guide`: both are
  reachable from the start screen, where there is no folder yet).
- `APPX.pending(fn)` adds unsaved changes (values / disable / count) that go
  through the same save and undo as the goals. Views that write other files
  (`#/raw`, `#/keys`, `#/uosc`) keep their own save, as the old pages did.

No view talks to the backend except through `api.js`, and all text goes through `I18N.t('app.*')`.

### Order (one stacked PR each)

1. `APPX` registry in `app.js`, no behaviour change. The existing views stay in
   `app.js`: moving them is churn without a fix (AGENTS.md: no drive-by unifying).
2. `#/shaders`.
3. `#/all` unlisted keys + my groups, and `#/uosc`.
4. `#/raw` and `#/report`.
5. `#/downloads` and `#/guide`.
6. Soft retire (decided 2026-12-12): the old pages stay on disk but nothing in the new app
   links to them any more ("Classic interface" is gone from the menu), and every old page
   shows a notice that it is retired, with a link to the new app (`initRetiredNotice()` in
   `api.js`, one place for all nine pages). `/index.html` is **not** redirected yet: the
   `verify.py` browser checks (i18n, status bar, context menu, hotkeys, motion, stdio, Tauri)
   load it directly.
7. Later, after the new views have been in use for a while: delete the old pages, `state.js`,
   `style.css` and the `i18n-zh2en.js` entries only they used, and move the ~130 tests and
   ~10 `verify.py` checks that drive them onto `app.html`. That is a grey-list deletion
   (AGENTS.md: more than 5 files), so it is proposed first.

## Known gaps

- Old pages are retired but still on disk until step 7; they are only reachable by typing their URL.
- `#/report`: line comments from "Add a comment to every line" come from `core/notes.py`, which is Chinese only,
  so they are written in Chinese in both languages.
- `#/report`: a few analyzer issues repeat a checkup rule in other words (e.g. interpolation without `tscale`).
  The old page showed both as well; merging them would change `core/report.py` output and needs its own change.
