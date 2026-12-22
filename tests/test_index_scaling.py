"""A workspace scan must not repeat whole-workspace work for every file."""

import pytest

from visor.parser import dependencies, watcher
from visor.parser.dependencies import SourceListing, resolve_import_target


@pytest.fixture
def workspace(tmp_path, test_db, monkeypatch):
    monkeypatch.setenv("VISOR_RETRIEVAL_MODE", "lexical")
    monkeypatch.setattr(watcher, "db_client", test_db)
    test_db.workspace_root = str(tmp_path)
    return tmp_path


def _call_edges(db):
    return db.conn.execute(
        "SELECT target_symbol, to_node, resolution FROM edges "
        "WHERE relation_type = 'CALLS' ORDER BY target_symbol"
    ).fetchall()


def test_scan_walks_sources_and_resolves_calls_once(workspace, test_db, monkeypatch):
    for index in range(8):
        (workspace / f"m{index}.py").write_text(
            f"import os\nimport json\n\ndef run_{index}():\n    return 1\n", "utf-8"
        )
    listings, resolutions = [], []

    class CountingListing(SourceListing):
        def __init__(self, root):
            listings.append(root)
            super().__init__(root)

    resolve = test_db.resolve_call_edges
    monkeypatch.setattr(watcher, "SourceListing", CountingListing)
    monkeypatch.setattr(dependencies, "SourceListing", CountingListing)
    monkeypatch.setattr(
        test_db, "resolve_call_edges", lambda: resolutions.append(1) or resolve()
    )

    watcher.index_workspace(str(workspace))

    assert len(listings) == 1
    assert len(resolutions) == 1


def test_scan_resolves_only_calls_with_one_definition(workspace, test_db):
    (workspace / "a.py").write_text("def shared():\n    return 1\n", "utf-8")
    (workspace / "b.py").write_text(
        "def main():\n    shared()\n    unique()\n", "utf-8"
    )
    # Indexed after the caller, so an early lookup would see one ``shared``.
    (workspace / "c.py").write_text(
        "def shared():\n    return 2\n\ndef unique():\n    return 3\n", "utf-8"
    )

    watcher.index_workspace(str(workspace))

    assert _call_edges(test_db) == [
        ("shared", "shared", "unresolved"),
        ("unique", str(workspace / "c.py"), "internal"),
    ]


def test_single_file_update_still_resolves_its_calls(workspace, test_db):
    (workspace / "a.py").write_text("def helper():\n    return 1\n", "utf-8")
    watcher.index_workspace(str(workspace))
    (workspace / "b.py").write_text("def main():\n    helper()\n", "utf-8")

    watcher.index_file(str(workspace / "b.py"), skip_changelog=True)

    assert _call_edges(test_db) == [("helper", str(workspace / "a.py"), "internal")]


def test_shared_listing_resolves_like_a_fresh_one(workspace):
    nested = workspace / "pkg" / "deep"
    nested.mkdir(parents=True)
    (nested / "util.py").write_text("", "utf-8")
    source = workspace / "main.py"
    source.write_text("", "utf-8")
    shared = SourceListing(workspace)

    for target in ("deep.util", "deep.util", "missing.module"):
        assert resolve_import_target(
            str(source), target, str(workspace), shared
        ) == resolve_import_target(str(source), target, str(workspace))
    assert resolve_import_target(str(source), "deep.util", str(workspace), shared) == [
        str(nested / "util.py")
    ]


def test_symbol_and_edge_lookups_use_an_index(test_db):
    for query in (
        "SELECT file_path FROM code_nodes WHERE name = 'x' AND file_path != 'y'",
        "SELECT id FROM code_nodes WHERE file_path = 'x'",
        "SELECT id FROM edges WHERE to_node = 'x' AND relation_type = 'CALLS'",
    ):
        plan = test_db.conn.execute(f"EXPLAIN QUERY PLAN {query}").fetchall()
        assert all("SCAN" not in row[3] for row in plan), (query, plan)
