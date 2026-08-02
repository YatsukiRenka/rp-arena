# RP Arena

**English** | [简体中文](README.zh-CN.md)

A local web arena for benchmarking roleplay prompts across multiple LLMs side
by side. Run the same roleplay on any number of models at once in a single
page, compare prompt variants head to head, and export the transcripts for
human review.

![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue)
![Dependencies: flask + requests](https://img.shields.io/badge/deps-flask%20%2B%20requests-green)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/YatsukiRenka/rp-arena?include_prereleases)](https://github.com/YatsukiRenka/rp-arena/releases)
[![Tests](https://github.com/YatsukiRenka/rp-arena/actions/workflows/test.yml/badge.svg)](https://github.com/YatsukiRenka/rp-arena/actions/workflows/test.yml)

<img width="3108" height="1832" alt="RP Arena running the same opening across several models side by side" src="https://github.com/user-attachments/assets/6e8f32a2-4b0f-4295-b80d-02b494bb6001" />

## Contents

- [Why RP Arena](#why-rp-arena)
- [Features](#features)
- [Quick start](#quick-start)
  - [Windows (no Python required)](#windows-no-python-required)
  - [Moving local data to another drive or folder](#moving-local-data-to-another-drive-or-folder)
  - [Running from Python](#running-from-python)
  - [Frontend development](#frontend-development)
- [Updating](#updating)
- [Uninstalling](#uninstalling)
- [Configuration](#configuration)
  - [Channels and reasoning settings](#channels-and-reasoning-settings)
- [Project layout](#project-layout)
- [Notes and limitations](#notes-and-limitations)
- [License](#license)

## Why RP Arena

When you are tuning roleplay prompts — character cards, world books, framework
prompts — you need to know:

- How differently does the same prompt behave on Claude / GPT / Gemini / GLM /
  DeepSeek / some open-weight model?
- How much does a single edit change the result (dropping one protocol line,
  rewriting a persona)?
- After many turns, does the model get more verbose, or does the persona fall
  apart?

RP Arena turns those questions into side-by-side cards: broadcast one opening
to every model, then continue each card independently, and finally export every
conversation — with scoring slots — in one click for human review.

## Features

- **Six provider families.** OpenAI Responses API, Anthropic Messages API,
  Gemini Interactions API (falls back to GenerateContent), DeepSeek, GLM, and
  generic OpenAI-compatible Chat Completions. Endpoint and key are configured
  per channel, so third-party relays work.
- **Named configuration profiles.** One profile is one complete setup
  (channels + prompts + cards, like a game cartridge). Save any number of them
  and switch from the top bar; conversation history is isolated per profile and
  saved automatically on switch. Create, save-as, rename and delete are all
  supported, as is exporting a profile to a standalone JSON file and importing
  it back.
- **Streaming output** (on by default, can be disabled per card). Each card
  exposes its provider's native reasoning controls instead of flattening every
  vendor's mechanism into one generic "thinking budget".
- **Message experience.** Markdown rendering on both sides, formatted live
  while the model streams. The copy button, token counts and timings are
  available the moment a reply completes. Click the stats to see input /
  output / thinking tokens, cache-write and cache-read tokens, cache hit rate,
  total time and time-to-first-token — token counts come from the upstream
  `usage` field when present, and are estimated locally and labelled as such
  when it is missing. Long conversations load only the most recent 80 messages
  and page older history in as you scroll up, without affecting sending, undo
  or export.
- **World-book trigger simulation.** `.+` constant entries are injected every
  turn; every other entry is keyword-scanned against the last N messages and
  injected only on a hit — reproducing the behaviour of common character-card
  platforms.
- **Prompt profiles and replacement rules.** The system prompt is assembled
  from a framework file, a world book, and an inline custom prompt (persona /
  extra rules). Replacement rules are edited as ordered find → replace pairs
  and applied to the assembled result, so you can run A/B ablations, remove a
  protocol or reword instructions without editing the source files. An
  assembly preview is included.
- **Game-card JSON import/export.** A prompt profile can extract `pre_prompt`
  and the world book directly from a game-card JSON in the 风月 (Fengyue)
  platform format, or be exported against the same template skeleton
  (non-message fields left empty).
- **Visual configuration and responsive layout.** Channels (including
  per-model connectivity tests), prompts, card layout and the Debug / Info /
  Warning / Error log level are all set from the in-page Settings dialog. The
  top bar, cards, settings, statistics and About page adapt to both desktop and
  mobile widths.
- **Usage accounting, About page and safe updates.** A separate local ledger
  aggregates request count, input, output, cache-write, cache-read and cache
  hit rate for all profiles or a single one over any date range, and lists
  per-request logs (time / card / channel / model / prompt / tokens /
  latency). Clearing a conversation does not clear historical usage; a "clear
  records" button resets the whole ledger when you want that. The About page
  shows the version, runtime environment and a local-privacy note, renders
  GitHub Release notes as Markdown, and supports manual check, checksum
  verification and install.
- **Merged review export.** Every session is written into a single
  `review.md`, automatically grouped into prompt comparison sets by identical
  channel/model. Each group carries its own `REVIEW_BLOCK`, blinded
  candidates, complete per-turn context and a scoring table, with the identity
  map at the end of the file; a `scores.csv` summary table ships alongside it.
- **Claude Code disguise and 1M context** (optional). The anthropic channel
  can send Claude Code client fingerprint headers, which is compatible with
  relays that only admit Claude Code traffic; an `sk-ant-oat` OAuth token
  switches to Bearer authorization automatically; 1M context is enabled per
  model from the model list (it adds the `context-1m-2025-08-07` beta header,
  and is always on when the model name contains `[1m]`).
- **Light/dark themes**, session state persisted to disk, local logs
  (`logs/`), and failed-send errors plus retry information kept on the card for
  troubleshooting.

## Quick start

### Windows (no Python required)

Pick one file from the GitHub Release:

| File | Best for | How to use |
|---|---|---|
| `rp-arena-vX.Y.Z-windows-installer.exe` | Most Windows users | Double-click to install; desktop and Start-menu shortcuts are created. |
| `rp-arena-vX.Y.Z-windows-portable.zip` | No installation — a USB stick or a self-contained folder | Unzip and double-click `RP Arena.exe`. Configuration and records stay in that folder. |
| `rp-arena-vX.Y.Z-python.zip` | You already have Python 3.9+ | Unzip and double-click `安装依赖并启动.bat` ("install dependencies and start"). |

The Windows EXE opens the RP Arena page in your browser and keeps a small
"running" window open; close that window to stop the local service. On first
run the installed build keeps configuration, keys, sessions and logs in
`%LOCALAPPDATA%\RP Arena\data\`. You can move that at any time from
**Settings → General**, and uninstalling never deletes this data.

### Moving local data to another drive or folder

After the first start, open **Settings → General → Local data directory**,
pick or type a new dedicated folder (for example `D:\RP Arena Data`), then
click **Migrate and restart**. Configuration, API keys, sessions, usage, logs,
custom assets and the update cache are copied over; afterwards close the
"RP Arena is running" window and start the program again. The old copy is
cleaned up only after the new location starts successfully.

Choose an empty dedicated folder. Do not pick a drive root, and do not pick a
parent or child of the current data directory. If a portable build is pointed
at an external directory, its data no longer travels with the unzipped folder.
The advanced workflow of starting with a custom config file does not support
migration from the settings page.

### Running from Python

```bash
pip install flask requests
python rp_arena.py        # first run generates data/config.json from config.example.json
```

Open <http://127.0.0.1:7860>, go to **Settings → Channels**, fill in your
`base_url` and `api_key`, hit **Test** on each model to confirm connectivity,
then go back to the main page:

1. Type an opening scene into **Broadcast** at the top to send it to every
   card;
2. Reply, undo (↩) or reroll (clear with ⟲ and send again) on each card
   independently;
3. **Export all** downloads a single zip (containing the merged `review.md`
   and `scores.csv`); the save location is up to your browser. A human can
   read the whole thing in one file, while an AI reviewer should be given one
   `REVIEW_BLOCK` at a time.

`samples/` ships a minimal example set (framework prompt, world book, user
persona, ablation variant) so the full flow works out of the box; swap in your
own files for real use. The Python ZIP also includes `启动 RP Arena.bat`
("start RP Arena") and `安装依赖并启动.bat` ("install dependencies and start")
so no commands need to be typed.

### Frontend development

Since v2.0.0 the frontend is Vue 3 + TypeScript + Vite. **Node.js is not
required** for the Windows EXE or for ordinary Python use: the Vue production
build is committed and shipped in the Release. Node.js 20.19+ or 22.12+ is
only needed when modifying frontend source:

```bash
# Terminal 1: Flask API
python rp_arena.py

# Terminal 2: Vue HMR dev server (npm install the first time, npm ci afterwards)
npm ci
npm run dev             # http://127.0.0.1:5173, /api is proxied to 7860

npm run typecheck       # TypeScript / Vue SFC type check
npm run build           # emits static/dist/app.js and app.css
```

If the backend is not on the default address, set `VITE_BACKEND_TARGET` before
starting Vite. The production build uses fixed file names and is committed to
the repository, so Flask, the Release ZIP, the built-in updater and the
rollback path never need npm on a user's machine.

## Updating

Windows installer and portable builds are currently upgraded by downloading a
new Release: run the new `windows-installer.exe` over the existing install, or
unzip the new portable build into a new directory while keeping the data
directory selected in **General** (by default the old directory's `data/` and
`assets/`). Python builds also support the in-page updater below.

### One-click update from the About page (Python builds)

From the first version that includes the built-in updater, open
**Settings → About**:

1. Click **Check for updates** to see the latest stable release, its notes and
   the package size. To try pre-releases, tick **Allow beta updates** next to
   it first. That preference lives in the current browser only, and the version
   check must be repeated after toggling it.
2. When a new version is available, click **Download and update**. Current
   settings are saved first, and the package is only executed after it passes
   the SHA256 digest published by GitHub.
3. The service exits, and a standalone updater backs up the managed program
   files, installs the new version and restarts.
4. The page refreshes automatically once the `/api/about` health check passes.
   If installation or startup fails, the updater restores the previous program
   files and restarts the old version.

The updater only replaces the program files declared in
`update_manifest.json`. It never overwrites or uploads `data/` (configuration,
keys, sessions, usage), `.venv/`, custom `assets/`, or legacy top-level data
directories. The two most recent program backups are kept in
`.updates/backups/`, and troubleshooting logs in `.updates/updater.log`. On
Windows an update opens a new service window; `Ctrl+C` in that window still
stops the service.

Checking for updates contacts GitHub only after you click the button, and
never sends configuration, keys, sessions or usage statistics. The Windows EXE
build can check the version and jump to the Release page, but will not apply a
source ZIP to an EXE — download the matching installer or portable package
instead.

### Manual update

Stop the service with `Ctrl+C` in the terminal running RP Arena before
updating manually. Back up the following local data first:

- `data/`: the active configuration and API keys (`data/config.json`), named
  profiles (`data/configs/`), conversation history (`data/state/`) and the
  usage ledger (`data/usage/`) all live in this one directory. `data/logs/`
  usually need not be kept.
- Any files you added yourself that a prompt profile references, for example
  prompts and world books under `assets/`.
- Installations upgraded from older versions may still have legacy top-level
  directories such as `exports/`; keep them if you need them.

#### Installations cloned with Git

Run, in the project directory:

```bash
git pull --ff-only
python -m pip install -r requirements.txt
python rp_arena.py
```

Use `git status` beforehand to check whether you modified code or sample
files; commit or back up local changes before updating. If the browser still
shows the old interface, force-refresh with `Ctrl+F5`.

#### Installations from the Python ZIP

1. Download `rp-arena-vX.Y.Z-python.zip` and unzip it into a **new**
   directory. Do not extract the archive over the old directory.
2. Copy the whole `data/` directory from the old location (for the legacy
   layout, copy `config.json`, `configs/`, `state/` and `usage/`; the new
   version migrates them into `data/` on startup), along with any prompt/world
   book files you added.
3. Do not overwrite the new `rp_arena.py`, `templates/`, `static/` or
   `config.example.json` with the old ones.
4. Double-click `安装依赖并启动.bat`, or run
   `python -m pip install -r requirements.txt` followed by
   `python rp_arena.py` in the new directory.
5. Delete the old directory only after confirming that configuration, history
   and the interface all look right.

Existing configuration and history are read directly by the new version; the
program never deletes this local data during an update.

## Uninstalling

1. **Windows installer build:** close the "RP Arena is running" window, then
   uninstall RP Arena from Windows **Installed apps**. To also remove keys,
   sessions and logs, check the current local data directory in
   **Settings → General** first; if it was never migrated, it is
   `%LOCALAPPDATA%\RP Arena\`.
2. **Windows portable build:** close the running window. To keep your data,
   back up the local data directory shown in **Settings → General** (by
   default `data/` and `assets/` inside the unzipped folder), then delete the
   whole unzipped directory.
3. **Python build:** stop the service with `Ctrl+C` in its terminal. To keep
   your data, back up `data/` and your custom prompt/world-book files, then
   delete the project directory.
4. If the Python build's dependencies live in a dedicated virtualenv, deleting
   `.venv/` is enough. If they were installed globally and no other Python
   project uses them, run `python -m pip uninstall flask requests`.
5. To clear the last browser-side preference, delete the site data for
   <http://127.0.0.1:7860>; only the light/dark theme is stored there.

## Configuration

`data/config.json` is the active profile and nearly every field can be edited
in the UI; snapshots of named profiles live in
`data/configs/<profile>.json`:

| Block | Fields |
|---|---|
| Top level | `port` `profile` `log_level` (`DEBUG`/`INFO`/`WARNING`/`ERROR`) |
| `channels` | `id` `type` (`openai`/`anthropic`/`gemini`/`deepseek`/`glm`/`openai-compatible`) `base_url` `api_key` `models[]` `cc_disguise` `ctx1m{model:true}` (last two are anthropic-only) |
| `prompts` | `id` `base_prompt_file` `worldbook_file` `persona` (inline custom prompt) `scan_depth` `replacements[["find","replace"],...]` |
| `sessions` | `id` `channel` `model` `prompt` `params{temperature,max_tokens,stream,… provider-specific reasoning fields}` |

The top-level `profile` field records the active profile name; conversation
history is stored under `data/state/<profile>/`.

### Channels and reasoning settings

| Type | Official `base_url` prefilled on creation | Per-card settings |
|---|---|---|
| OpenAI | `https://api.openai.com/v1` | `reasoning.effort` and `reasoning.mode` on the Responses API |
| Anthropic | `https://api.anthropic.com` | adaptive/disabled/manual thinking, display mode, `output_config.effort`, manual token budget for older models |
| Gemini | `https://generativelanguage.googleapis.com` | Interactions/GenerateContent, `thinking_level`, `thinking_summaries`, or `thinkingBudget` on the legacy endpoint |
| Deepseek | `https://api.deepseek.com` | `thinking.type`, `reasoning_effort` (`high`/`max`); `temperature` is omitted automatically when thinking is on |
| GLM | `https://open.bigmodel.cn/api/paas/v4` | `thinking.type` and `reasoning_effort` (the latter on GLM-5.2 and newer only) |
| OpenAI-compatible | fill in manually | Generic Chat Completions parameters only; no vendor-private reasoning fields are sent |

When you switch channel type, the address is replaced with the target type's
official address only if it is empty or still the previous type's official
address; any other address you typed is kept as is. Legacy `thinking_mode` /
`thinking_budget` values on old cards are still read, and are migrated to the
current channel's own fields once the card parameters are saved.

The world-book JSON format is documented in the comments inside
`samples/sample_worldbook.json`, and is compatible with common "world book
template" import formats.

## Project layout

```
rp_arena.py            # server (single-file Flask)
desktop_launcher.py    # Windows EXE launch / single instance / exit status window
frontend/              # Vue 3 + TypeScript source and the Vite dev entry
  └─ src/api/          #   Flask JSON/SSE adapter layer
  └─ src/stores/       #   sessions, configuration, profiles and streaming state
  └─ src/components/   #   main UI plus settings components split by domain
templates/index.html   # Flask production mount point
static/css/            # theme, main UI and settings style sources
static/dist/           # committed Vite production build (app.js / app.css)
package.json           # HMR, type-check and production build commands
vite.config.ts         # /api dev proxy and fixed-name output configuration
updater.py             # standalone install, health check and rollback process
update_manifest.json   # managed program files shipped in the Release ZIP
packaging/             # PyInstaller, portable ZIP and Inno Setup build scripts
requirements-build.txt # EXE build dependencies, for CI/maintainers only
config.example.json    # configuration template
samples/               # minimal example prompts
tests/                 # unit tests
data/                  # all runtime data (gitignored, contains keys)
  ├─ config.json       #   active profile
  ├─ configs/          #   named profile snapshots
  ├─ state/            #   conversation history, one directory per profile
  ├─ usage/            #   append-only usage ledger, separate from history
  └─ logs/             #   runtime logs
.updates/              # update downloads, program backups and update log (gitignored)
```

Source checkouts and Python builds keep data in the project directory; the
Windows portable build defaults to `RP Arena/data/` inside the unzipped
folder; the Windows installer build defaults to
`%LOCALAPPDATA%\RP Arena\data/` on first run. All three can be migrated to a
dedicated directory from **Settings → General**, and none of them ever package
runtime data into a Release.

## Notes and limitations

- The server listens on `127.0.0.1` only and is meant for local use. The
  active configuration and profile snapshots under `data/` contain API keys;
  they are excluded in `.gitignore` — do not commit them. Profile files
  produced by **Export selected** contain keys too, so do not share them. If
  you bind a non-loopback address with `--host`, any client on the same
  network can read the configuration (keys included) and use your channels — a
  warning is printed at startup, and you should only do this on a fully
  trusted network.
- On the first upgrade to the standalone usage ledger, statistics metadata
  from existing sessions is migrated into `usage/`. Old messages did not store
  a send date individually, so their date range is approximated from the last
  modification time of the corresponding session file.
- Cache statistics come from upstream `usage` and are never guessed from
  prompt length. All channels use the same definition: input = uncached input
  + cache writes + cache reads. OpenAI-compatible endpoints usually report
  cache reads only, Anthropic can report both writes and reads, and Gemini
  usually reports reads only. Hit rate is computed only over requests that
  actually returned cache fields; relays that never return them are counted as
  "cache unknown". Usage saved before the upgrade has no cache fields and
  cannot be reconstructed retroactively.
- Third-party relays support parameters (such as `reasoning_effort`)
  inconsistently; error messages are passed through verbatim to the card and
  the logs.

## License

Copyright (C) 2026 Yatsuki Renka

Unless a file states otherwise, this project is released under the
[GNU Affero General Public License v3.0 only](LICENSE). You may use, modify,
distribute and commercially use it, but when distributing a derivative or
offering a modified version to users over a network, you must provide the
complete corresponding source to those users under AGPL-3.0-only and keep the
same license.

For closed-source integration or distribution without the AGPL obligations,
contact the author through [GitHub](https://github.com/YatsukiRenka) to
negotiate separate licensing.
