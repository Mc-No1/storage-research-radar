# Storage Research Radar — AGENTS.md

Lean routing map for AI agents. Keep this file under 60 lines; put detailed rules in `TAXONOMY.md` or `.agents/skills/`.

## Directory Map
- `server.py`: CLI entrypoint (`--refresh`, `--backfill`, `--translate`, `--reclassify`, `--triage-decisions`, `--export-static`, `--checkpoint`, `--status`, `--backup`).
- `radar/`: Zero-dependency Python stdlib backend (`config.py`, `storage.py`, `taxonomy.py`, `intelligence.py`, `translate.py`, `decision_triage.py`, `exporter.py`, `digest.py`, `notifier.py`, `pipeline.py`, `connectors/`).
- `web/`: Vanilla static frontend (`index.html`, `style.css`, `tokens.css`, `js/main.js`, `js/render.js`, `js/daily.js`, `js/dialogs.js`, `js/store.js`).
- `data/radar.sqlite3`: Persistent SQLite WAL intelligence store (history preserved).
- `tests/`: Python `unittest` suite covering taxonomy, connectors, security, translation, decision triage, static export.
- `.github/workflows/daily.yml`: Deterministic 2x daily CST refresh (`07:37` / `19:37`) and GitHub Pages deploy.
- `.agents/`: `hooks.json` (hard invariants & post-edit checks) and `skills/radar-triage/SKILL.md`.

## Verification Commands
- JS syntax: `node --check web/js/main.js web/js/render.js` (or modified `.js` files)
- Targeted unit test: `python3 -m unittest tests.test_taxonomy -q` (swap module as needed)
- Full test suite: `python3 -m unittest discover -s tests -q`
- Static export: `python3 server.py --export-static dist/pages` (zero `/api/*` requests, zero 404s in static mode)
- DB WAL checkpoint: `python3 server.py --checkpoint`
- Desktop & mobile UI check: `1440×900` and `390×844` via built-in `/browser`

## Model & Pattern Routing
- Planning / taxonomy edge cases / architecture changes: strong reasoning model on `High`; run `/grill-me` or `/plan` before big refactors.
- Routine edits, unit tests, single-connector fixes: `Medium` or lightweight executor (`Hydrogen` / `Helium`), or Orchestrator (`Neon` + `Hydrogen`).
- Batch verification of `unverified` / `unknown` items: `/run-workflow` with read-only lightweight workers returning JSON.
- Multi-file independent edits + verifier: `/swarm` (max 3 active workers; one writer per file).
- Weekly unattended triage: `/automation` → Draft PR (never push directly to `main`).
- Cross-model review: audit UI/UX or large diffs in a separate model family before merging.

## Non-Negotiable Invariants
1. **Zero paid APIs & zero third-party runtime deps**: Python 3.10+ stdlib only; `radar/decision_triage.py` (`gemini-decision-2`) is strictly opt-in via `GEMINI_DECISION_API_KEY` and only touches public data.
2. **Orthogonal UI invariant (`TAXONOMY.md`)**: Switching any top-level `kind` (`科研进展`/`政策文件`/`市场报告`/`产业动态`) MUST clear `state.category` (tech filter).
3. **Strict solid-state & policy semantics (`TAXONOMY.md`)**: Never promote ambiguous lithium battery items to `li-all-solid` or non-lithium solid-state to `li-all-solid`; never label `consultation`/`draft`/`interpretation` as `published`/`effective`.
4. **History preservation & audit trail**: Never drop historical rows from `items`, `item_sources`, or `source_runs`. Record every verification change in `items.extra_json` (`manual_verification` or `decision_triage`).
5. **No WAF/paywall bypassing & no fabricated dates**: Use official APIs (e.g. Crossref) for blocked sites; never replace `published_at` with `fetched_at` or Crossref `created`.
6. **Branch + PR workflow**: Never push directly to `main`; always checkpoint SQLite, run targeted + full tests, and open a PR for review.

## Deep References (read only when relevant)
- Taxonomy rules: `TAXONOMY.md`
- Pending triage runbook: `.agents/skills/radar-triage/SKILL.md`
- Known issues & legal API substitutions: `KNOWN_ISSUES.md`
- Verification history: `TEST_REPORT.md`
