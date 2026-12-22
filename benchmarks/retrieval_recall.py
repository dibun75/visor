"""Deterministic retrieval-only recall check against predeclared gold files.

This does not call a coding agent and does not measure whether a patch is correct.
It reports how many gold files appear among the first distinct files that
``build_context`` returns:

- ``pilot``: the 12 navigation tasks, over this checkout's ``src`` and ``tests``.
  Those files change over time, so compare runs only at the same revision.
- ``adversarial``: the four hidden-cause tasks, over the frozen fixture. The gold
  file never shares vocabulary with the query; it is one import away from a decoy.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

try:
    from benchmarks.context_coverage import context_files, score_gold_files
except ModuleNotFoundError:  # Direct script execution
    from context_coverage import context_files, score_gold_files

ROOT = Path(__file__).resolve().parents[1]
CUTOFFS = (3, 5)
_IGNORED = shutil.ignore_patterns(
    "node_modules", "__pycache__", "hud", "extension", "hud-dist", "*.pyc"
)


def _prepare_pilot(project: Path) -> list[dict[str, Any]]:
    project.mkdir()
    for folder in ("src", "tests"):
        shutil.copytree(ROOT / folder, project / folder, ignore=_IGNORED)
    shutil.copy(ROOT / "pyproject.toml", project / "pyproject.toml")
    manifest = json.loads((ROOT / "benchmarks/tasks/pilot.json").read_text("utf-8"))
    return [
        {
            "id": task["id"],
            "query": task["prompt"],
            "gold": [item for item in task["evidence"] if item.endswith(".py")],
        }
        for task in manifest["tasks"]
    ]


def _prepare_adversarial(project: Path) -> list[dict[str, Any]]:
    shutil.copytree(
        ROOT / "benchmarks/fixtures/adversarial_repo", project, ignore=_IGNORED
    )
    (project / "pyproject.toml").write_text(
        "[project]\nname='adversarial'\n", encoding="utf-8"
    )
    manifest = json.loads(
        (ROOT / "benchmarks/tasks/adversarial.json").read_text("utf-8")
    )
    return [
        {"id": task["id"], "query": task["query"], "gold": task["gold_files"]}
        for task in manifest["tasks"]
    ]


SUITES = {"pilot": _prepare_pilot, "adversarial": _prepare_adversarial}


def run_suite(suite: str) -> dict[str, Any]:
    """Index the suite's project in a throwaway home and score every task."""
    scratch = Path(tempfile.mkdtemp(prefix="visor-recall-")).resolve()
    project = scratch / "project"
    overrides = {
        "VISOR_HOME": str(scratch / "home"),
        "WORKSPACE_ROOT": str(project),
        "VISOR_RETRIEVAL_MODE": "lexical",
    }
    previous = {key: os.environ.get(key) for key in overrides}
    os.environ.update(overrides)
    try:
        tasks = SUITES[suite](project)

        from visor.db.client import db_client
        from visor.parser.watcher import index_workspace
        from visor.tools.context_engine import build_context

        db_client.reinitialize(str(project))
        index_workspace(str(project))

        rows = []
        for task in tasks:
            files = context_files(build_context(task["query"]), project)
            row = {"id": task["id"], "files": files}
            for cutoff in CUTOFFS:
                row[f"recall_at_{cutoff}"] = score_gold_files(
                    task["gold"], files[:cutoff]
                )["recall"]
            row["recall"] = score_gold_files(task["gold"], files)["recall"]
            rows.append(row)
        metrics = [f"recall_at_{cutoff}" for cutoff in CUTOFFS] + ["recall"]
        return {
            "suite": suite,
            "mean": {
                name: round(sum(row[name] for row in rows) / len(rows), 3)
                for name in metrics
            },
            "tasks": rows,
            "claim": "retrieval recall only; not an agent-correctness result",
        }
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(scratch, ignore_errors=True)


def main() -> int:
    print(json.dumps([run_suite(suite) for suite in SUITES], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
