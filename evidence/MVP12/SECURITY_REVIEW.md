# MVP12 P1 — security self-review (securitymaxxing:diff)
Scope: `git diff 98ab085..HEAD` excluding recorded run data. Verdict: **Safe to merge with follow-ups** (follow-up applied, below).

Checked: new route `GET /api/mvp12` (same guard posture as `/api/mvp8`: no auth layer in app, localhost bind by default; constant file path, no request input);
no removed/weakened checks; no secrets; no new dependencies; `crosszone/*.py` has no subprocess/eval/network/socket use, writes only fixed paths
under `evidence/MVP12/` (no route to real OT — §1.4); `mvp12.js` innerHTML sinks fed only by same-origin JSON generated from constants.

| # | Severity | Finding | Status |
|---|---|---|---|
| 1 | Informational | A few numeric/ID fields (`scenario_id`, `n`, `ref_seq`, `status` in a class attr, `t`) went into innerHTML unescaped; `href` scheme not restricted. Requires repo write access to abuse. | **Fixed**: wrapped in `esc()`/`fmt()`, class whitelisted, `href` limited to `https://attack.mitre.org/` |
