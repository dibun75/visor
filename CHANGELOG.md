# Changelog

All notable changes to V.I.S.O.R. will be documented in this file.

## [1.6.0] — 2026-12-22

V.I.S.O.R. 1.6.0 searches the code itself instead of only names and docstrings, follows imports to related files, and indexes large repositories much faster. Version 1.5.0 was prepared but never published, so upgrading from 1.4.2 also brings everything listed under 1.5.0: `visor install`, `visor map`, and the move to Python 3.11 or newer. Upgrade with `uv tool upgrade visor-mcp` or `pip install -U visor-mcp`, then run `visor index` once in each project you use from the terminal.

- Lexical search now covers the source code of each symbol, not only its path, name, and docstring. `camelCase` names match as separate words, words are stemmed, common English words are ignored, and the location of the workspace on disk no longer affects matches.
- `build_context` now adds symbols from files that the top three hit files import, merged by reciprocal rank fusion, so it can surface a cause that shares no words with the query. These carry the reason `Imported by a top search hit`. Search rank now counts in the final score; ties used to fall back to alphabetical order.
- **Index rebuild:** the index format changed. The MCP server rebuilds it automatically; terminal users should run `visor index` once. The local index is larger because it now stores symbol source text under `~/.visor/`.
- Indexing no longer slows down with the square of the repository size. A 414-file, 11,700-symbol repository that did not finish in 10 minutes now takes about 15 seconds. The scan lists source files once, resolves calls once at the end, and looks up symbols through database indexes.
- A full scan no longer links a call to one definition when several files define that name. The result used to depend on the order in which files were indexed.
- Added `benchmarks/retrieval_recall.py`, a retrieval-only recall check with regression floors in the test suite. Mean gold-file recall in the first five files rose from 0.51 to 0.71 on the 12 pilot tasks and from 0 to 1.0 on the four adversarial tasks. Both suites are small, and neither measures patch correctness.
- The adversarial benchmark now uses its published 1.4.2 contexts, because current retrieval finds the files that the benchmark needs to be missing.
- Updated locked dependencies, including filelock 4.3.0 and transformers 5.25.0 in the optional semantic stack, and the build tooling for the HUD and extension.

## [1.5.0] — 2026-11-28 (not published; released as part of 1.6.0)

V.I.S.O.R. 1.5.0 adds one-command client setup (`visor install` / `visor uninstall`) and a shareable dependency map (`visor map`), and drops Python 3.10. Upgrade with `uv tool upgrade visor-mcp` or `pip install -U visor-mcp`.

- **Breaking:** dropped Python 3.10 support; V.I.S.O.R. now requires Python 3.11 or newer. Python 3.10 reached end of life in October 2026, and every patched `filelock` release (4.2.1 and later) requires Python 3.11, so the optional semantic extra can now resolve a patched `filelock` everywhere (#66).

- Added tests for JSX/TSX parsing, `visor doctor`/`visor status`, relative links in the public docs, and the HUD extension's server launch choices; the extension now finds `uv` in the usual Windows install locations (#69–#73).

- Added `visor map`, which exports the indexed import graph as a single self-contained interactive HTML file (no IDE, no network) plus `VISOR_REPORT.md` with hub files, likely entry points, most-depended-on symbols, and import cycles. Only relative paths, symbol names, and counts are exported.

- Added `visor install` and `visor uninstall`. They detect Claude Code, Codex CLI, Cursor, and Gemini CLI, register the `visor` MCP server and the `visor-context` Agent Skill in each, and optionally add a Claude Code SessionStart hook (`--hook`). Both support `--dry-run`, `--client`, `--json`, and `--force`; they print every changed file, back up edited configs, and never replace a different existing entry or edited Skill without `--force`. The Skill now ships inside the wheel.

- Validated sentence-transformers 6.2.0 with the optional semantic stack and 130 tests; retained MCP 1.x and runtime-aligned Node/VS Code type definitions after incompatible major-update testing.

- Added a reproducible adversarial retrieval benchmark with four hidden-cause tasks, audited gold-file omission, decoy coverage, required causal-file edits, and recovery versus wrong-location outcome reporting. Published the sanitized 48-cell result with a deliberately inconclusive correctness interpretation.

## [1.4.2] — 2026-11-02

V.I.S.O.R. 1.4.2 is a dependency-security maintenance release. It raises the supported dependency floors used by the Python package and refreshes the optional semantic stack. Application and HUD behavior are unchanged.

- Raised the GitPython floor to 3.2.1 and the MCP floor to 1.30.0, staying below MCP 2.
- Refreshed transitive runtime dependencies in the HTTP and server stack, including certifi, PyJWT, anyio, cryptography, Starlette, python-multipart, idna, and pydantic-settings.
- Updated the optional semantic stack, including sentence-transformers 5.7.0, transformers 5.10.4, and fsspec 2026.6.0.
- The optional semantic resolution now selects torch 2.13.0 and setuptools 84.2.1.
- Python 3.10 remains supported. Its optional semantic dependency graph is currently limited to `filelock` 4.1.0 because patched `filelock` releases require Python 3.11. The base installation and published artifacts do not bundle `filelock`; follow-up is tracked in issue #66.

## [1.4.1] — 2026-11-02

### Extension

- Ordinary repositories now launch the installed package with `uv tool run visor-mcp`.
- A configured `visor-mcp` executable no longer requires `uv`.
- Removed the unused HUD proxy settings.

### Skills

- Custom strategies accept only `intent_override`, `scoring_bias`, and `tool_priority`.
- Scoring weights accept `exact`, `same`, `embed`, `dep`, and `recency`.
- `tool_priority` now supplies `recommended_next`.
- Removed unsupported intent overrides from the seeded skills.

### Packaging and validation

- The Python wheel no longer includes the HUD or extension source, so the published package stays in the 60 KB range.
- Removed generated Playwright output, unused HUD template assets, the unused square logo, the unused drift image, and the obsolete bootstrap script.
- CI checks the whole tree, wheel contents, Playwright HUD tests, extension compilation, and VSIX packaging.

### Documentation

- Corrected the lexical default, skill count, C# support, HUD wording, Code of Conduct link, scoring examples, and database-reset instructions.

## [1.4.0] — 2026-11-02

### Explicit retrieval feedback

- Added workspace-scoped feedback for useful, irrelevant, and missing files. The same workspace, normalized query, and file updates one record.
- Similar later queries can apply one bounded ranking adjustment. The similarity threshold is 0.6, the cap is ±0.35, and the weight halves every 30 days. Reasons name the feedback contribution.
- Added `visor feedback` and the MCP tools `record_context_feedback`, `list_context_feedback`, `delete_context_feedback`, and `clear_context_feedback`. Feedback does not change import or call edges and is separate from agent memory.

## [1.3.0] — 2026-11-01

### C# support

- Added tree-sitter parsing for `.cs` files. The indexer extracts namespaces, classes, structs, interfaces, records, enums, methods, constructors, and using directives.
- Added call edges for direct calls and member-access calls. This is structural extraction, not C# type or overload resolution.

## [1.2.1] — 2026-10-31

### Patch benchmark

- Added a three-task patch fixture with machine-checked evaluators, isolated worktrees, separate native and V.I.S.O.R. command templates, and interrupt cleanup for agent child processes.
- Published the 36-cell patch pilot summary. All 36 patches passed. Token and runtime intervals are reported with their limits and are not a universal savings claim.
- Recomputed 95% paired intervals for the preserved v1.2.0 diagnostic records without republishing raw provider logs.

### Maintenance

- Upgraded GitHub Actions and CI JavaScript runtimes to Node.js 24.
- Hardened the benchmark harness with immutable revisions, shell-safe arguments,
  explicit context provenance, and enforced timeouts.
- Added a security policy and Codex CLI installation guidance.
- Updated supported HUD tooling and reproducible release installs.

## [1.2.0] — 2026-10-31

### Terminal-first and offline retrieval

- Added `visor index`, `visor status`, and `visor doctor` for explicit headless workflows.
- Made SQLite FTS lexical retrieval the offline default; semantic embeddings are now an optional extra.
- Hardened workspace detection and index integrity across CLI and MCP use.
- Changed `visor init` to print configuration for review instead of editing IDE files.

### Agent integration and evaluation

- Added a portable `visor-context` Agent Skill with Codex, Claude Code, and generic-agent guidance.
- Added a reproducible paired-agent benchmark harness and 12-task pilot manifest.
- Removed unsupported performance claims until paired benchmark evidence is available.

### Packaging note

This release contains no benchmark-performance claim. The paired-agent harness
is included so results can be gathered and reviewed separately.

---

## [1.1.1] — 2026-04-21

### 🔄 Workflow-Aware Graph Strategies (4 new, 29 total)

New graph traversal strategies for common development workflows:

- `test-first-resolver` — Surfaces test files matching the symbol under edit, boosts recently-failing tests
- `fault-tracer` — Backward traversal from error site through call chain to find originating fault
- `pre-commit-scanner` — Surfaces test suites, CI configs, and build scripts for pre-completion verification
- `change-impact-mapper` — Maps downstream blast radius of modified files for code review preparation

---

## [1.1.0] — 2026-04-19

### 🧠 Full Skill Library — 25 Built-In Graph Strategies

Expanded from 7 → 25 built-in graph traversal strategies across three tiers:

**Tier 1 — High-Value Analysis (6 new):**
- `test-coverage-mapper` — Reverse dependency mapping for test ↔ source relationships
- `api-flow-tracer` — Trace API request lifecycle from route to database
- `schema-analyzer` — Database schema, ORM models, and migration analysis
- `red-team-scanner` — Offensive attack chain mapping (MITRE ATT&CK-inspired)
- `deployment-mapper` — CI/CD pipeline and infrastructure file analysis
- `mcp-tool-designer` — MCP server tool design pattern analysis

**Tier 2 — Framework-Specific (5 new):**
- `react-optimizer` — React/Next.js component tree and render optimization
- `css-analyzer` — Stylesheet, design token, and specificity analysis
- `rust-analyzer` — Rust ownership, trait resolution, and lifetime tracking
- `python-analyzer` — Import graph, decorator, and async pattern detection
- `node-analyzer` — Node.js async chains, middleware stacks, and package audit

**Tier 3 — Domain-Specific (7 new):**
- `i18n-scanner` — Internationalization and hardcoded string detection
- `frontend-analyzer` — UI component hierarchy and accessibility audit
- `e2e-flow-tracer` — End-to-end user flow tracing (UI → API → DB)
- `documentation-mapper` — Documentation coverage analysis
- `lint-validator` — Code quality pattern and anti-pattern detection
- `mobile-ux-analyzer` — Mobile component and navigation flow analysis
- `game-asset-mapper` — Game asset dependency and scene graph mapping

---

## [1.0.9] — 2026-04-19

### 🧠 New Built-In Graph Strategies
Ported three popular agent skills into native V.I.S.O.R. Graph Traversal Strategies:
- **`security-auditor`**: Heavy dependency weighting to track data flows from entry points to sinks for vulnerability analysis.
- **`clean-code-reviewer`**: High semantic embedding weighting for architectural adherence and code smell detection.
- **`systematic-debugger`**: Extreme dependency weighting to trace exact execution paths for root cause analysis.

---

## [1.0.8] — 2026-04-19

### ⚠️ Context Drift Warnings (HUD Integration)
- Per-file drift detection: `get_telemetry()` now returns `drift_files[]` listing exactly which files changed locally
- Extended drift detection window from 60s → 120s for better visibility
- New amber hexagonal `DriftWarningPulse` ring on 3D graph nodes (visually distinct from the existing red "recently modified" ring)
- New `DriftPanel` overlay in the 3D HUD listing affected filenames
- Enhanced `TelemetryHUD` sidebar section with file count and individual file names
- VS Code extension forwards drift data to webview via `driftFilesData` message
- Zero new dependencies — all changes leverage existing `watchdog` → `file_changelog` infrastructure

---

## [1.0.7] — 2026-04-18

### 🎨 Branding & Asset Standardization
- New high-contrast "Cyber Eye" icon replacing the generic telescope icon
- Deployed icon variants: `hero.png` (128px), `logo_square.png` (256px), `icon.png` (512px)
- Fixed icon blending issues on dark/light backgrounds in Open VSX and GitHub
- Replaced MP4 demo with web-optimized GIF for inline autoplay on all platforms
- Switched all documentation media to absolute raw GitHub URLs for marketplace compatibility

### 📖 Documentation
- Streamlined installation section with `uvx visor-mcp init` as the primary method
- Added side-by-side benchmark proof table ("The Proof: Why You Need V.I.S.O.R.")
- Collapsed per-IDE manual configs into a single expandable `<details>` block

### 🔒 Security & CI
- Added CodeQL scanning workflow for Python and JavaScript
- Extended Dependabot to cover npm dependencies (HUD + Extension)
- Cleaned up Actions history

---

## [1.0.6] — 2026-04-18

### 📖 Documentation Overhaul
- Rewrote main README to be beginner-friendly with plain English descriptions
- Added "What Can You Do With It?" section with 4 real-world usage examples
- Fixed marketplace link: VS Code Marketplace → Open VSX
- Fixed Antigravity config: removed `WORKSPACE_ROOT` env var (auto-detected since v1.0.2)
- Updated tool count: 16 → 17 (added `set_hud_focus`)
- Added Open VSX badge to badge row
- Rewrote extension README for Open VSX with example prompts
- Added missing CHANGELOG entries for v1.0.2 through v1.0.5
- Updated TROUBLESHOOTING.md with modern `uvx visor-mcp` config
- Documented `session.list_roots()` auto-detection in ARCHITECTURE.md
- Added `set_hud_focus` tool documentation to MCP_TOOLS.md

---

## [1.0.5] — 2026-04-18

### 📖 Documentation
- Added comprehensive README for the V.I.S.O.R. HUD extension (shown on Open VSX page)
- Documents all features, installation, configuration, and architecture

---

## [1.0.4] — 2026-04-18

### 📦 First Combined Release (PyPI + Open VSX)
- Python MCP package published to PyPI automatically on release
- VS Code extension published to Open VSX automatically on release
- Created `dibun75` namespace on Open VSX for verified publishing
- IDE extensions now auto-update via Open VSX registry

---

## [1.0.3] — 2026-04-18

### 🔧 CI Pipeline
- Added Open VSX publish workflow to GitHub Actions
- Bumped versions for first combined PyPI + Open VSX release attempt

---

## [1.0.2] — 2026-04-17

### 🧠 Dynamic Workspace Detection
- V.I.S.O.R. now auto-detects the active project workspace via MCP `session.list_roots()` API
- Fixed critical bug where the server indexed the home directory / pip packages instead of the user's project
- Removed reliance on `WORKSPACE_ROOT` environment variable — detection is now automatic
- Added `VectorDBClient.reinitialize()` for runtime database switching when workspace changes

### 🧪 Test Isolation
- Test fixtures now use isolated temporary databases
- Fixed tests leaking into the user's real `~/.visor/` workspace database
- All 43 tests passing reliably in CI

### 🔧 Code Quality
- Applied `ruff` formatting to all source files in `src/visor/`

---

## [0.10.1] — 2026-04-17

### 🔧 Hotfix

**Bundled HUD into Extension**
- Fixed "HUD Build Not Found" error when opening non-visor workspaces
- React HUD assets are now bundled inside the `.vsix` instead of being loaded from the workspace folder
- Extension uses `context.extensionPath` for all UI asset resolution

**Simplified Telemetry to Per-Workspace**
- Removed "ALL WORKSPACES" cross-workspace aggregation from the HUD
- Token counter now shows only the current workspace's usage: `TOKENS PROCESSED · {WORKSPACE_NAME}`
- Removed per-workspace breakdown bar chart — each workspace is self-contained
- Added `get_workspace_telemetry()` DB method for efficient single-workspace queries

---

## [0.10.0] — 2026-04-17

### 🏗️ Hub-and-Spoke Database Architecture

**Dual-Database Design**
- Split monolithic `visor_memory.db` into `~/.visor/hub.db` (global) + `~/.visor/workspaces/{hash}/graph.db` (per-workspace)
- Hub stores: workspace registry, telemetry logs, custom skills, agent memory
- Spoke stores: code_nodes, edges, vec_code_nodes, file_changelog, ui_state
- Deterministic path resolution — no more `VISOR_DB_PATH` environment variable

**Per-Workspace Telemetry**
- `get_telemetry` returns token usage scoped to the active workspace
- Workspace auto-registration on MCP server boot
- Cached workspace stats (node count, token usage) in the hub registry

**HUD Enhancements**
- Token counter shows workspace-scoped usage with workspace name context
- Graph database scale shows current workspace node count

**Auto-Migration**
- On first boot, discovers old monolith DBs in `~/.cache/visor/` and extension storage
- Copies global tables to hub, workspace tables to spokes
- Deduplicates custom skills, tags telemetry/memory with workspace context
- Leaves old DBs intact as backups

**Extension Cleanup**
- Removed `VISOR_DB_PATH` from extension env — Python uses `~/.visor/` convention directly
- Removed `context.storageUri` dependency for DB path resolution

---

## [0.8.0] — 2026-04-13

### 🚀 Skill-Orchestrated AI Engine (Wave 1)

**Skill Execution Layer**
- Skills are now first-class execution strategies with JSON `strategy` fields
- `intent_override` — force a specific scoring profile (BUG_FIX, EXPLAIN, REFACTOR)
- `scoring_bias` — override individual signal weights per skill
- `tool_priority` — recommended tool sequences for agents
- 4 pre-loaded skills auto-seeded on first boot: `bug-fixer`, `architecture-explainer`, `refactor-assistant`, `performance-optimizer`

**Context Intelligence Engine v2**
- 5-signal scoring: exact match + co-location + embedding + dependency + **recency**
- Explainable reasoning: human-readable justification for every selected node
- Token metrics: `estimated_tokens_without`, `estimated_tokens_with`, `reduction_percent`
- `prompt_ready` export: pre-formatted text block for direct AI injection
- Precise AST-bounded code snippet extraction (replaces generic docstrings)
- Automatic truncation with `... [N lines truncated] ...` for oversized functions

**CLI Interface**
- `visor context "query"` — general context retrieval
- `visor fix "description"` — bug investigation (auto-applies `bug-fixer` skill)
- `visor explain "module"` — architecture exploration (`architecture-explainer` skill)
- `visor trace source target` — shortest path between files
- `visor drift` — recent file modification report

**MCP Tool Upgrades**
- `build_context` now accepts optional `skill` parameter
- `add_custom_skill` now accepts optional `strategy` JSON
- `list_custom_skills` returns strategy data

---

## [0.7.0] — 2026-04-12

### Intelligence Refinement Phase

- Intent classification: BUG_FIX, REFACTOR, EXPLAIN, DEFAULT
- Recency scoring from `file_changelog` timestamps
- Debug observability: per-node scoring signal breakdown
- Database sandboxing via `VISOR_DB_PATH` / `~/.cache/visor/`

---

## [0.5.0] — 2026-04-12

### Context Intelligence Engine v1

- 16 MCP tools across 5 categories
- Multi-signal scoring formula (4 signals)
- Token budget enforcement (8,000 cap)
- Dual-mode drift detection (hash + timestamp)
- 3D WebGPU HUD with force-directed graph
- Tree-sitter AST indexing (Python, TypeScript, JavaScript, TSX)
- Semantic embeddings via all-MiniLM-L6-v2
- Persistent agentic memory with vector recall
