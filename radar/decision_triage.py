"""Optional Tier-2 semantic triage via Gemini Decisions API (`gemini-decision-2`).

Strictly opt-in and zero third-party dependencies (Python stdlib urllib only):
- If GEMINI_DECISION_API_KEY is unset, all entrypoints skip cleanly and exit 0.
- Uses ONLY public metadata (title, summary, kind, source, DOI/URL). Never send secrets
  or private data on the Google AI Studio free tier.
- Evaluates narrow atomic questions in a single zero-output-token prefill pass and
  composes TAXONOMY.md rules in deterministic Python code with conservative thresholds.
- Dry-run by default: callers must explicitly pass apply=True to write to SQLite.
"""
from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from radar import config
from radar.storage import connect

LOG = logging.getLogger("storage_radar.decision_triage")

DECISIONS_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/decisions"
DEFAULT_MODEL = "gemini-decision-2"
DEFAULT_THRESHOLD = 0.92

# Atomic question schemas (kept fixed in production shape for threshold stability).
SOLID_STATE_QUESTIONS: dict[str, dict[str, Any]] = {
    "has_partial_or_liquid_cue": {
        "type": "noul",
        "instructions": (
            "Does this item describe or rely on liquid electrolyte, carbonate solvent, ionic liquid, "
            "deep eutectic, gel polymer, semi-solid, quasi-solid, or hybrid solid-liquid configuration?"
        ),
        "criteria": {
            "true_description": "Explicitly mentions liquid, carbonate, ionic liquid, gel, semi-solid, quasi-solid, or hybrid solid-liquid electrolyte/battery.",
            "false_description": "Explicitly all-solid-state without liquid/gel/semi-solid/quasi-solid cues, or does not mention electrolyte phase.",
        },
    },
    "is_all_solid_state": {
        "type": "noul",
        "instructions": (
            "Does the text explicitly confirm a fully/all-solid-state battery (ASSLB/ASSB/全固态/纯固态) "
            "rather than merely saying generic 'solid-state'?"
        ),
        "criteria": {
            "true_description": "Explicitly says all-solid-state, fully solid-state, ASSLB, ASSB, 全固态, or 纯固态.",
            "false_description": "Only says ambiguous 'solid-state', or discusses conventional liquid/semi-solid/quasi-solid/gel batteries or non-battery topics.",
        },
    },
    "is_lithium_battery": {
        "type": "noul",
        "instructions": "Is the primary subject a lithium battery, lithium-ion, lithium-metal, or lithium-sulfur battery/cell/electrolyte?",
        "criteria": {
            "true_description": "Primary technology is lithium-based battery/cell/electrolyte (including LFP, NCM, Li-metal, Li-S, Li6PS5Cl, LLZO).",
            "false_description": "Primary technology is non-lithium (Na/Mg/Zn/K/flow/hydro/CAES/hydrogen) or unrelated to battery chemistry.",
        },
    },
    "is_non_lithium_solid": {
        "type": "noul",
        "instructions": "Is the primary subject a non-lithium solid-state battery (e.g., sodium, magnesium, zinc, potassium solid-state)?",
        "criteria": {
            "true_description": "Solid-state battery explicitly centered on Na, Mg, Zn, K, Al, or Ca rather than Li.",
            "false_description": "Lithium-based battery or not a solid-state battery.",
        },
    },
    "importance_tier": {
        "type": "score",
        "instructions": "Rate the research or industry significance of this energy-storage item.",
        "criteria": [
            "Routine incremental update or narrow note",
            "Useful technical or market progress worth tracking",
            "Significant technical breakthrough, major policy rule, or large project milestone",
            "Flagship milestone (top-tier journal breakthrough, national mandatory rule/standard, or GW-scale shift)",
        ],
    },
}

POLICY_STATUS_QUESTIONS: dict[str, dict[str, Any]] = {
    "importance_tier": {
        "type": "score",
        "instructions": "Rate the policy impact of this document on the energy storage sector.",
        "criteria": [
            "Minor news note or statistical recap",
            "Informational guidance or regional update",
            "Substantive rule, funding scheme, consultation, or provincial list",
            "Major binding national/regional energy storage regulation or market reform",
        ],
    },
    "is_policy_document": {
        "type": "noul",
        "instructions": "Is this a formal regulatory/policy status item (rule, draft, consultation, interpretation, repeal, or official list)?",
        "criteria": {
            "true_description": "A formal notice, rule, regulation, standard, consultation/public notice, draft, interpretation, or repeal.",
            "false_description": "A news announcement, press release, open letter, statistical article, funding PR, or research scenario study.",
        },
    },
    "policy_status": {
        "type": "choice",
        "instructions": "Classify the exact lifecycle status of this policy document.",
        "criteria": {
            "consultation": "Public consultation, request for comments, draft for comment (征求意见稿/项目清单公示).",
            "draft": "Early draft or proposal not yet formally open for comment or issued (草案).",
            "effective": "Explicitly stated as currently in force / effective date reached (已生效/现行有效/施行).",
            "interpretation": "Official Q&A, explainer, or interpretation of another issued policy (解读/答记者问/图解).",
            "other_non_rule": "News article, statistical report, scenario study, open letter, or funding announcement without regulatory status.",
            "published": "Formally issued notice, rule, order, standard, reply, or enforcement case (正式印发/发布).",
            "repealed": "Explicitly repealed, expired, or superseded (废止/失效).",
        },
    },
}


def _validate_probability(val: Any, name: str) -> float:
    """Validate Decision 2 probability over full [0, 1] bounds (never clamp to [0.01, 0.99])."""
    num = float(val)
    if num < 0.0 or num > 1.0:
        raise ValueError(f"probability {name}={num} out of [0, 1] bounds")
    return num


def _default_post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout: float = 20.0,
) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def call_decisions_api(
    shared_input: str,
    questions: dict[str, dict[str, Any]],
    *,
    api_key: str,
    model: str = DEFAULT_MODEL,
    endpoint: str = DECISIONS_ENDPOINT,
    timeout: float = 20.0,
    post_json: Callable[[str, dict[str, Any], dict[str, str], float], dict[str, Any]] = _default_post_json,
) -> dict[str, Any]:
    if not shared_input.strip():
        raise ValueError("shared_input must be non-empty")
    payload = {
        "model": model,
        "input": shared_input,
        "questions": questions,
    }
    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
    }
    data = post_json(endpoint, payload, headers, timeout)
    if not isinstance(data, dict) or not isinstance(data.get("answers"), dict):
        raise ValueError("unexpected Decisions API response payload (missing 'answers')")
    return data


def _build_item_input(row: dict[str, Any]) -> str:
    parts = [
        f"Kind: {row.get('kind') or ''}",
        f"Source: {row.get('source') or ''}",
        f"Title: {row.get('title') or ''}",
    ]
    if row.get("doi"):
        parts.append(f"DOI: {row['doi']}")
    if row.get("url"):
        parts.append(f"URL: {row['url']}")
    summary = (row.get("summary") or "").strip()
    if summary:
        parts.append(f"Summary: {summary[:4000]}")
    return "\n".join(parts)


def decide_solid_state(
    answers: dict[str, Any],
    *,
    threshold: float = DEFAULT_THRESHOLD,
) -> dict[str, Any]:
    """Compose atomic Decisions API answers into strict TAXONOMY.md solid-state status."""
    p_li = _validate_probability(answers["is_lithium_battery"]["noul"], "is_lithium_battery")
    p_all = _validate_probability(answers["is_all_solid_state"]["noul"], "is_all_solid_state")
    p_partial = _validate_probability(answers["has_partial_or_liquid_cue"]["noul"], "has_partial_or_liquid_cue")
    p_non_li_solid = _validate_probability(answers["is_non_lithium_solid"]["noul"], "is_non_lithium_solid")
    low = 1.0 - threshold

    if p_non_li_solid >= threshold and p_li <= low:
        return {
            "proposed_status": "not_applicable",
            "proposed_tag": "other-solid",
            "needs_review": 0,
            "reason": f"non_li_solid={p_non_li_solid:.3f}, li={p_li:.3f}",
        }
    if p_li <= low:
        return {
            "proposed_status": "not_applicable",
            "proposed_tag": None,
            "needs_review": 0,
            "reason": f"not_lithium (li={p_li:.3f})",
        }
    if p_li >= threshold and p_partial >= threshold:
        return {
            "proposed_status": "confirmed_non_all_solid",
            "proposed_tag": "li-other",
            "needs_review": 0,
            "reason": f"li={p_li:.3f}, partial_or_liquid={p_partial:.3f}",
        }
    if p_li >= threshold and p_all >= threshold and p_partial <= low:
        return {
            "proposed_status": "confirmed_all_solid",
            "proposed_tag": "li-all-solid",
            "needs_review": 0,
            "reason": f"li={p_li:.3f}, all_solid={p_all:.3f}, partial_or_liquid={p_partial:.3f}",
        }
    return {
        "proposed_status": "unverified",
        "proposed_tag": None,
        "needs_review": 1,
        "reason": f"below_threshold (li={p_li:.3f}, all={p_all:.3f}, partial={p_partial:.3f}, non_li_solid={p_non_li_solid:.3f})",
    }


def decide_policy_status(
    answers: dict[str, Any],
    *,
    threshold: float = DEFAULT_THRESHOLD,
) -> dict[str, Any]:
    """Compose atomic policy Decisions API answers without promoting non-rules or consultations."""
    p_doc = _validate_probability(answers["is_policy_document"]["noul"], "is_policy_document")
    ps = answers["policy_status"]
    choice = str(ps.get("choice") or "other_non_rule")
    conf = _validate_probability(ps.get("confidence", 0.0), "policy_status.confidence")

    allowed_statuses = {"consultation", "draft", "effective", "interpretation", "published", "repealed"}
    if p_doc >= threshold and choice in allowed_statuses and conf >= threshold:
        return {
            "proposed_status": choice,
            "reason": f"is_policy_document={p_doc:.3f}, choice={choice}, confidence={conf:.3f}",
        }
    return {
        "proposed_status": "unknown",
        "reason": f"kept_unknown (is_policy_document={p_doc:.3f}, choice={choice}, confidence={conf:.3f})",
    }


def _update_li_tags(cn: Any, item_id: str, target_tag: str) -> None:
    if target_tag == "li-all-solid":
        cn.execute("DELETE FROM item_tech_tags WHERE item_id=? AND tag='li-other'", (item_id,))
        cn.execute("INSERT OR IGNORE INTO item_tech_tags(item_id, tag) VALUES(?, 'li-all-solid')", (item_id,))
    elif target_tag == "li-other":
        cn.execute("DELETE FROM item_tech_tags WHERE item_id=? AND tag='li-all-solid'", (item_id,))
        cn.execute("INSERT OR IGNORE INTO item_tech_tags(item_id, tag) VALUES(?, 'li-other')", (item_id,))
    elif target_tag == "other-solid":
        cn.execute("DELETE FROM item_tech_tags WHERE item_id=? AND tag='li-all-solid'", (item_id,))
        cn.execute("INSERT OR IGNORE INTO item_tech_tags(item_id, tag) VALUES(?, 'other-solid')", (item_id,))


def _append_audit(extra_json_raw: str | None, record: dict[str, Any]) -> str:
    try:
        extra = json.loads(extra_json_raw or "{}")
        if not isinstance(extra, dict):
            extra = {}
    except Exception:
        extra = {}
    history = extra.get("decision_triage")
    if not isinstance(history, list):
        history = [history] if history else []
    history.append(record)
    extra["decision_triage"] = history
    return json.dumps(extra, ensure_ascii=False)


def triage_pending_items(
    *,
    db_path: Path | None = None,
    api_key: str | None = None,
    model: str = DEFAULT_MODEL,
    threshold: float = DEFAULT_THRESHOLD,
    limit: int = 20,
    delay_sec: float = 0.35,
    apply: bool = False,
    post_json: Callable[[str, dict[str, Any], dict[str, str], float], dict[str, Any]] = _default_post_json,
) -> dict[str, Any]:
    """Run optional Tier-2 triage on unverified solid-state and unknown policy items."""
    key = (api_key if api_key is not None else os.getenv("GEMINI_DECISION_API_KEY", "")).strip()
    if not key:
        return {
            "ok": True,
            "skipped": True,
            "reason": "GEMINI_DECISION_API_KEY not set (stdlib offline mode preserved)",
            "attempted": 0,
            "proposed_changes": 0,
            "applied": 0,
            "results": [],
        }

    if not (0.5 < threshold <= 1.0):
        raise ValueError(f"threshold must be in (0.5, 1.0], got {threshold}")

    now = config.utcnow_iso()
    results: list[dict[str, Any]] = []
    input_tokens = 0
    errors = 0

    with connect(db_path) as cn:
        ss_rows = [
            dict(r)
            for r in cn.execute(
                "SELECT id, kind, source, title, doi, url, summary, solid_state_status, extra_json "
                "FROM items WHERE solid_state_status='unverified' ORDER BY id LIMIT ?",
                (max(0, limit),),
            ).fetchall()
        ]
        rem = max(0, limit - len(ss_rows))
        ps_rows = [
            dict(r)
            for r in cn.execute(
                "SELECT id, kind, source, title, doi, url, summary, policy_status, extra_json "
                "FROM items WHERE kind='政策文件' AND (policy_status='unknown' OR policy_status IS NULL OR policy_status='') "
                "ORDER BY id LIMIT ?",
                (rem,),
            ).fetchall()
        ] if rem > 0 else []

        for row in ss_rows:
            try:
                resp = call_decisions_api(
                    _build_item_input(row),
                    SOLID_STATE_QUESTIONS,
                    api_key=key,
                    model=model,
                    post_json=post_json,
                )
                usage = resp.get("usage") or {}
                input_tokens += int(usage.get("total_input_tokens") or 0)
                decision = decide_solid_state(resp["answers"], threshold=threshold)
                entry = {
                    "id": row["id"],
                    "field": "solid_state_status",
                    "from": row["solid_state_status"],
                    "to": decision["proposed_status"],
                    "proposed_tag": decision["proposed_tag"],
                    "reason": decision["reason"],
                    "title": row["title"],
                    "model": model,
                    "threshold": threshold,
                    "triaged_at": now,
                    "applied": False,
                }
                if apply and decision["proposed_status"] != row["solid_state_status"]:
                    audit_extra = _append_audit(
                        row.get("extra_json"),
                        {
                            "triaged_at": now,
                            "model": model,
                            "field": "solid_state_status",
                            "from": row["solid_state_status"],
                            "to": decision["proposed_status"],
                            "threshold": threshold,
                            "reason": decision["reason"],
                            "answers": resp["answers"],
                            "usage": usage,
                        },
                    )
                    cn.execute(
                        "UPDATE items SET solid_state_status=?, needs_review=?, extra_json=?, updated_at=? WHERE id=?",
                        (decision["proposed_status"], decision["needs_review"], audit_extra, now, row["id"]),
                    )
                    if decision["proposed_tag"]:
                        _update_li_tags(cn, row["id"], decision["proposed_tag"])
                    entry["applied"] = True
                results.append(entry)
            except Exception as exc:
                errors += 1
                LOG.warning("decision triage failed for %s: %s", row["id"], exc)
                results.append({"id": row["id"], "field": "solid_state_status", "error": str(exc)})
            if delay_sec > 0:
                time.sleep(delay_sec)

        for row in ps_rows:
            try:
                resp = call_decisions_api(
                    _build_item_input(row),
                    POLICY_STATUS_QUESTIONS,
                    api_key=key,
                    model=model,
                    post_json=post_json,
                )
                usage = resp.get("usage") or {}
                input_tokens += int(usage.get("total_input_tokens") or 0)
                decision = decide_policy_status(resp["answers"], threshold=threshold)
                cur_ps = row.get("policy_status") or "unknown"
                entry = {
                    "id": row["id"],
                    "field": "policy_status",
                    "from": cur_ps,
                    "to": decision["proposed_status"],
                    "reason": decision["reason"],
                    "title": row["title"],
                    "model": model,
                    "threshold": threshold,
                    "triaged_at": now,
                    "applied": False,
                }
                if apply and decision["proposed_status"] != cur_ps and decision["proposed_status"] != "unknown":
                    audit_extra = _append_audit(
                        row.get("extra_json"),
                        {
                            "triaged_at": now,
                            "model": model,
                            "field": "policy_status",
                            "from": cur_ps,
                            "to": decision["proposed_status"],
                            "threshold": threshold,
                            "reason": decision["reason"],
                            "answers": resp["answers"],
                            "usage": usage,
                        },
                    )
                    cn.execute(
                        "UPDATE items SET policy_status=?, extra_json=?, updated_at=? WHERE id=?",
                        (decision["proposed_status"], audit_extra, now, row["id"]),
                    )
                    entry["applied"] = True
                results.append(entry)
            except Exception as exc:
                errors += 1
                LOG.warning("decision triage failed for %s: %s", row["id"], exc)
                results.append({"id": row["id"], "field": "policy_status", "error": str(exc)})
            if delay_sec > 0:
                time.sleep(delay_sec)

    proposed = sum(
        1 for r in results if not r.get("error") and r.get("to") not in (r.get("from"), "unknown", "unverified")
    )
    applied = sum(1 for r in results if r.get("applied"))
    return {
        "ok": errors == 0,
        "skipped": False,
        "model": model,
        "threshold": threshold,
        "apply": apply,
        "attempted": len(results),
        "proposed_changes": proposed,
        "applied": applied,
        "errors": errors,
        "total_input_tokens": input_tokens,
        "total_output_tokens": 0,
        "results": results,
    }


def backtest_manual_verifications(
    *,
    db_path: Path | None = None,
    api_key: str | None = None,
    model: str = DEFAULT_MODEL,
    threshold: float = DEFAULT_THRESHOLD,
    delay_sec: float = 0.35,
    post_json: Callable[[str, dict[str, Any], dict[str, str], float], dict[str, Any]] = _default_post_json,
) -> dict[str, Any]:
    """Evaluate Decisions API accuracy/false-positives against prior manual_verification labels."""
    key = (api_key if api_key is not None else os.getenv("GEMINI_DECISION_API_KEY", "")).strip()
    if not key:
        return {
            "ok": True,
            "skipped": True,
            "reason": "GEMINI_DECISION_API_KEY not set",
            "total": 0,
            "results": [],
        }

    rows_out: list[dict[str, Any]] = []
    exact = 0
    abstained = 0
    wrong = 0
    input_tokens = 0

    with connect(db_path) as cn:
        labeled = cn.execute(
            "SELECT id, kind, source, title, doi, url, summary, solid_state_status, policy_status, extra_json "
            "FROM items WHERE extra_json LIKE '%manual_verification%' ORDER BY id"
        ).fetchall()

    for raw in labeled:
        row = dict(raw)
        try:
            mv = json.loads(row.get("extra_json") or "{}").get("manual_verification") or {}
        except Exception:
            continue
        if isinstance(mv, list):
            mv = mv[-1] if mv else {}
        field = mv.get("field")
        truth = mv.get("to")
        if field not in ("solid_state_status", "policy_status") or not truth:
            continue

        qs = SOLID_STATE_QUESTIONS if field == "solid_state_status" else POLICY_STATUS_QUESTIONS
        resp = call_decisions_api(_build_item_input(row), qs, api_key=key, model=model, post_json=post_json)
        input_tokens += int((resp.get("usage") or {}).get("total_input_tokens") or 0)
        dec = (
            decide_solid_state(resp["answers"], threshold=threshold)
            if field == "solid_state_status"
            else decide_policy_status(resp["answers"], threshold=threshold)
        )
        pred = dec["proposed_status"]
        if pred == truth:
            verdict = "match"
            exact += 1
        elif pred in ("unverified", "unknown"):
            verdict = "abstain"
            abstained += 1
        else:
            verdict = "mismatch"
            wrong += 1
        rows_out.append({
            "id": row["id"],
            "field": field,
            "truth": truth,
            "pred": pred,
            "verdict": verdict,
            "reason": dec["reason"],
            "title": row["title"][:80],
        })
        if delay_sec > 0:
            time.sleep(delay_sec)

    total = len(rows_out)
    decided = exact + wrong
    return {
        "ok": True,
        "skipped": False,
        "model": model,
        "threshold": threshold,
        "total": total,
        "match": exact,
        "abstain": abstained,
        "mismatch": wrong,
        "precision_when_decided": round(exact / decided, 4) if decided else None,
        "total_input_tokens": input_tokens,
        "results": rows_out,
    }
