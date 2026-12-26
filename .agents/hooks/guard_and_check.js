#!/usr/bin/env node
/**
 * Cross-platform Antigravity lifecycle hook for storage-research-radar.
 * - `pre`: PreToolUse safety gate. Always exits 0; emits {"decision":"deny",...}
 *   on policy violations OR internal errors so workspace hooks fail closed.
 * - `post`: PostToolUse targeted check. Runs `node --check` on modified JS or
 *   py_compile + matching unittest module on modified Python files.
 */
"use strict";

const fs = require("fs");
const path = require("path");
const { spawnSync } = require("child_process");

function emit(obj) {
  process.stdout.write(JSON.stringify(obj));
  process.exit(0);
}

function readStdin() {
  return fs.readFileSync(0, "utf8");
}

function resolvePython() {
  for (const bin of ["python3", "python"]) {
    const res = spawnSync(bin, ["--version"], { encoding: "utf8", timeout: 5000 });
    if (res.status === 0) return bin;
  }
  return null;
}

function isProtectedRepoPath(p, cwd) {
  if (!p) return false;
  const resolved = path.resolve(cwd || process.cwd(), p).replace(/\\/g, "/");
  const root = path.resolve(cwd || process.cwd()).replace(/\\/g, "/");
  return resolved.startsWith(root);
}

const DESTRUCTIVE_DB_RE = /\b(DROP\s+TABLE|TRUNCATE\s+TABLE|DELETE\s+FROM)\s+(?:IF\s+EXISTS\s+)?(?:items|item_sources|source_runs)\b/i;
const RM_DB_RE = /(?:^|[\s;&|])(?:rm|del|Remove-Item)\b[^\n;&|]*radar\.sqlite3\b/i;
const PUSH_MAIN_RE = /\bgit\s+push\b[^\n;&|]*(?:\s+(?:--force|-f)\b|\b(?:origin\s+)?(?:main|master)\b)/i;
const DEP_INSTALL_RE = /(?:^|[\s;&|])(?:pip|pip3|uv\s+pip)\s+install\b/i;

function handlePre(payload) {
  const tc = payload.toolCall || {};
  const name = tc.name || "";
  const args = tc.args || {};
  const cwd = payload.cwd || process.cwd();

  if (name === "run_command") {
    const cmd = String(args.CommandLine || "");
    if (DESTRUCTIVE_DB_RE.test(cmd) || RM_DB_RE.test(cmd)) {
      emit({
        decision: "deny",
        reason: "Blocked by radar-safety-gate: never drop/delete historical rows or remove data/radar.sqlite3.",
      });
    }
    if (PUSH_MAIN_RE.test(cmd)) {
      emit({
        decision: "force_ask",
        reason: "radar-safety-gate: protected branch or force push detected. Use a feature branch and open a PR instead.",
      });
    }
    if (DEP_INSTALL_RE.test(cmd)) {
      emit({
        decision: "force_ask",
        reason: "radar-safety-gate: this repo enforces zero third-party Python runtime dependencies (stdlib only).",
      });
    }
    emit({});
  }

  if (name === "write_file" || name === "edit_file") {
    const targetPath = String(args.Path || "");
    const base = path.basename(targetPath).toLowerCase();
    if (
      isProtectedRepoPath(targetPath, cwd) &&
      (base === "requirements.txt" || base === "pyproject.toml" || base === "package.json")
    ) {
      emit({
        decision: "force_ask",
        reason: `radar-safety-gate: creating/editing ${base} may introduce third-party dependencies into a stdlib-only repo.`,
      });
    }
    emit({});
  }

  emit({});
}

const TEST_MAP = {
  "radar/taxonomy.py": "tests.test_taxonomy",
  "radar/translate.py": "tests.test_translate",
  "radar/decision_triage.py": "tests.test_decision_triage",
  "radar/exporter.py": "tests.test_static_export",
  "radar/digest.py": "tests.test_daily_digest",
  "radar/intelligence.py": "tests.test_intelligence_and_notifier",
  "radar/notifier.py": "tests.test_intelligence_and_notifier",
  "radar/pipeline.py": "tests.test_pipeline_resilience",
  "radar/storage.py": "tests.test_storage_and_migration",
};

function runCheck(cmd, args, cwd) {
  const res = spawnSync(cmd, args, {
    cwd,
    encoding: "utf8",
    timeout: 20000,
    maxBuffer: 512 * 1024,
  });
  if (res.status !== 0) {
    const detail = `${res.stdout || ""}${res.stderr || ""}`.trim().slice(0, 1500);
    return detail || `${cmd} exited with status ${res.status}`;
  }
  return null;
}

function handlePost(payload) {
  const tc = payload.toolCall || {};
  const args = tc.args || {};
  const targetPath = String(args.Path || "");
  if (!targetPath || payload.error) {
    emit({});
  }

  const cwd = payload.cwd || process.cwd();
  const abs = path.resolve(cwd, targetPath);
  const rel = path.relative(cwd, abs).replace(/\\/g, "/");
  if (rel.startsWith("..") || !fs.existsSync(abs)) {
    emit({});
  }

  let failure = null;
  let label = "";

  if (rel.startsWith("web/") && rel.endsWith(".js")) {
    label = `node --check ${rel}`;
    failure = runCheck(process.execPath, ["--check", abs], cwd);
  } else if (rel.endsWith(".py")) {
    const py = resolvePython();
    if (!py) {
      emit({});
    }
    label = `${py} -m py_compile ${rel}`;
    failure = runCheck(py, ["-m", "py_compile", abs], cwd);
    if (!failure) {
      const mappedTest = TEST_MAP[rel];
      const selfTest =
        rel.startsWith("tests/test_") && rel.endsWith(".py")
          ? rel.replace(/\//g, ".").replace(/\.py$/, "")
          : null;
      const testModule = mappedTest || selfTest;
      if (testModule) {
        const testRel = testModule.replace(/\./g, "/") + ".py";
        if (fs.existsSync(path.join(cwd, testRel))) {
          label = `${py} -m unittest ${testModule} -q`;
          failure = runCheck(py, ["-m", "unittest", testModule, "-q"], cwd);
        }
      }
    }
  } else if (rel === ".agents/hooks.json") {
    label = "JSON parse .agents/hooks.json";
    try {
      JSON.parse(fs.readFileSync(abs, "utf8"));
    } catch (err) {
      failure = String(err.message || err);
    }
  }

  if (failure) {
    const baseOut = String(payload.result || "");
    emit({
      overwriteResult: `${baseOut}\n\n[hook:radar-post-edit-check FAILED: ${label}]\n${failure}`,
    });
  }
  emit({});
}

const mode = process.argv[2] || "pre";
try {
  const raw = readStdin().trim();
  const payload = raw ? JSON.parse(raw) : {};
  if (mode === "post") {
    handlePost(payload);
  } else {
    handlePre(payload);
  }
} catch (err) {
  if (mode === "pre") {
    // Fail closed on unexpected internal errors while exiting 0 per Antigravity contract.
    emit({
      decision: "deny",
      reason: `radar-safety-gate internal error (fail-closed): ${err && err.message ? err.message : String(err)}`,
    });
  } else {
    emit({});
  }
}
