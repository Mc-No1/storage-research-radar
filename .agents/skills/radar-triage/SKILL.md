---
name: radar-triage
description: Audits and resolves unverified solid-state battery tags, unknown policy statuses, and pending browser UI checks in storage-research-radar using only free primary sources (Crossref, Europe PMC, OpenAlex, official policy pages) and zero paid APIs or local models.
---

# Storage Research Radar Triage Skill

Use this skill whenever the user asks to review pending items, fix taxonomy edge cases, or run desktop/mobile UI verification in `storage-research-radar`.

## Guardrails

- **Zero paid APIs, zero local models, zero Chrome login**: use only free public metadata APIs (`api.crossref.org`, `ebi.ac.uk/europepmc`, `api.openalex.org`), official source web pages, Python stdlib, and the built-in browser agent.
- **Follow `TAXONOMY.md` strictly**:
  - `confirmed_all_solid` (`li-all-solid`) requires explicit all-solid-state evidence (`all-solid-state`, `fully solid-state`, `全固态`, `ASSLB`, or `ASSB` clearly identified as lithium) with **no** liquid, ionic-liquid, carbonate, deep-eutectic, semi-solid, quasi-solid, or gel cues.
  - Non-lithium solid-state (Na/Mg/Zn/K) must go to `other-solid`, never `li-all-solid`.
  - When title and accessible abstract lack explicit confirmation, keep `solid_state_status='unverified'` and `needs_review=1`. Never guess.
  - Never label `consultation` / `draft` / `interpretation` as `published` or `effective`.
- **Audit trail**: record every manual verification update in `items.extra_json` under `manual_verification` with `verified_at`, `field`, `from`, `to`, `method`, and `evidence`.
- **History preservation**: never drop historical rows from `items`, `item_sources`, or `source_runs`.

## Procedure

1. **Inspect pending queue**: query `data/radar.sqlite3` for:
   - `solid_state_status='unverified'` (also check `item_tech_tags`)
   - `kind='政策文件' AND (policy_status='unknown' OR policy_status IS NULL OR policy_status='')`
   - `date_quality!='verified'`
2. **Verify against primary sources**:
   - Research papers: query Crossref, Europe PMC, and OpenAlex by DOI to read the full abstract before deciding.
   - Policy docs: fetch the official URL to distinguish `published`, `consultation`, `interpretation`, `repealed`, or genuinely non-rule `unknown`.
3. **Fix root causes first**: update regex rules in `radar/taxonomy.py` and add regression tests in `tests/test_taxonomy.py` whenever multiple items share a systematic rule gap.
4. **Update DB safely**: apply changes transactionally, update `item_tech_tags` when moving `li-other` ↔ `li-all-solid`, and run `python3 server.py --checkpoint`.
5. **Export & run headless UI verification**:
   - Run `python3 server.py --export-static dist/pages`.
   - Serve `dist/pages` locally (`python3 -m http.server 8765 -d dist/pages`) and verify desktop (`1440×900`) and mobile (`390×844`) viewports:
     - Orthogonal section switching clears tech filters (`科研进展`, `政策文件`, `市场报告`, `产业动态`).
     - Lithium battery tree distinguishes `全固态锂电池` vs `非全固态锂电池` and renders `全固态未确认` badges accurately.
     - Daily digest view (`每日新增`), search box, and detail/source health dialogs work with zero console/404 errors and zero `/api/*` requests in static snapshot mode.
6. **Verify tests & deliver PR**: run `python3 -m unittest discover -s tests -v`, update `KNOWN_ISSUES.md` / `TEST_REPORT.md` with exact numbers, push a branch, and open a PR for review.
