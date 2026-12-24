"""Static snapshot exporter for GitHub Pages and serverless hosting."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

from radar import VERSION, config
from radar.digest import build_daily_digest
from radar.storage import build_categories_payload, export_all_items, get_status

WEB_DIR = config.ROOT / "web"
STATIC_ASSETS = ("tokens.css", "style.css")
STATIC_META_TAG = '<meta name="radar-mode" content="static">'
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_./-]+$")
_JS_IMPORT_RE = re.compile(r"""(from\s+["']\./)([a-z0-9_-]+\.js)(["'])""")


def _write_json(path: Path, payload: Any) -> int:
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path.write_bytes(data)
    return len(data)


def _github_dispatch_meta() -> dict[str, str]:
    repo = (os.environ.get("RADAR_GITHUB_REPO") or os.environ.get("GITHUB_REPOSITORY") or "").strip()
    if not _REPO_RE.match(repo):
        repo = ""
    ref = (os.environ.get("RADAR_GITHUB_REF") or os.environ.get("GITHUB_REF_NAME") or "main").strip()
    if not _SAFE_SEGMENT_RE.match(ref):
        ref = "main"
    workflow_file = (os.environ.get("RADAR_WORKFLOW_FILE") or "daily.yml").strip()
    if not re.match(r"^[A-Za-z0-9_.-]+\.ya?ml$", workflow_file):
        workflow_file = "daily.yml"
    workflow_url = f"https://github.com/{repo}/actions/workflows/{workflow_file}" if repo else ""
    return {
        "github_repo": repo,
        "github_ref": ref,
        "workflow_file": workflow_file,
        "actions_workflow_url": workflow_url,
    }


def _export_js_modules(src_web: Path, dest: Path) -> dict[str, str]:
    """Copy web/js/*.js ES modules and rewrite relative imports with a transitive bundle hash."""
    js_src_dir = src_web / "js"
    if not js_src_dir.is_dir():
        return {}
    js_dest_dir = dest / "js"
    js_dest_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(js_src_dir.glob("*.js"))
    digest = hashlib.sha256()
    raw_texts: dict[str, str] = {}
    for f in files:
        data = f.read_bytes()
        digest.update(f.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(data)
        digest.update(b"\0")
        raw_texts[f.name] = data.decode("utf-8")
    bundle_ver = digest.hexdigest()[:8]
    names = set(raw_texts.keys())
    final_hashes: dict[str, str] = {}
    for name, txt in raw_texts.items():
        rewritten = _JS_IMPORT_RE.sub(
            lambda m: f"{m.group(1)}{m.group(2)}?v={bundle_ver}{m.group(3)}"
            if m.group(2) in names
            else m.group(0),
            txt,
        )
        (js_dest_dir / name).write_text(rewritten, encoding="utf-8")
        final_hashes[f"js/{name}"] = bundle_ver
    return final_hashes


def export_static_site(
    out_dir: Path,
    *,
    db_path: Path | None = None,
    web_dir: Path | None = None,
) -> dict[str, Any]:
    """Export frontend assets plus precomputed JSON snapshots for GitHub Pages."""
    src_web = web_dir or WEB_DIR
    dest = Path(out_dir)
    data_dir = dest / "data"
    if dest.exists():
        shutil.rmtree(dest)
    data_dir.mkdir(parents=True, exist_ok=True)

    asset_versions: dict[str, str] = {}
    for name in STATIC_ASSETS:
        src_file = src_web / name
        shutil.copy2(src_file, dest / name)
        asset_versions[name] = hashlib.sha256(src_file.read_bytes()).hexdigest()[:8]
    asset_versions.update(_export_js_modules(src_web, dest))

    html = (src_web / "index.html").read_text(encoding="utf-8")
    for rel_path, ver in asset_versions.items():
        html = html.replace(f'"./{rel_path}"', f'"./{rel_path}?v={ver}"')
    marker = '<meta name="theme-color" content="#f8f8f6">'
    if STATIC_META_TAG not in html:
        if marker in html:
            html = html.replace(marker, f"{marker}\n  {STATIC_META_TAG}", 1)
        elif "</head>" in html:
            html = html.replace("</head>", f"  {STATIC_META_TAG}\n</head>", 1)
    (dest / "index.html").write_text(html, encoding="utf-8")
    (dest / ".nojekyll").write_text("", encoding="utf-8")

    exported_at = config.utcnow_iso()
    categories = build_categories_payload(db_path=db_path)
    status = get_status(refresh_running=False, db_path=db_path)
    status["static_mode"] = True
    status["exported_at"] = exported_at
    status["version"] = VERSION
    status.update(_github_dispatch_meta())
    daily = build_daily_digest(days_limit=90, include_items=False, db_path=db_path)
    items = export_all_items(db_path=db_path)

    total_bytes = 0
    total_bytes += _write_json(data_dir / "categories.json", categories)
    total_bytes += _write_json(data_dir / "status.json", status)
    total_bytes += _write_json(data_dir / "daily.json", daily)
    total_bytes += _write_json(
        data_dir / "items.json",
        {"exported_at": exported_at, "total": len(items), "items": items},
    )
    return {
        "ok": True,
        "out_dir": str(dest),
        "total": len(items),
        "verified_dates": status.get("verified_dates", 0),
        "sources_total": len(status.get("sources") or []),
        "sources_ok": sum(1 for s in (status.get("sources") or []) if s.get("ok")),
        "daily_days": len(daily.get("days") or []),
        "today_count": daily.get("today_count", 0),
        "js_modules": sorted(k for k in asset_versions if k.startswith("js/")),
        "data_bytes": total_bytes,
        "exported_at": exported_at,
    }
