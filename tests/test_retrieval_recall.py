"""Recall floors for the benchmark tasks, plus the pieces that produce them."""

import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))

from benchmarks.retrieval_recall import run_suite
from visor.db.client import VectorDBClient
from visor.db.lexical import fts_match_expression, query_terms, split_identifiers
from visor.parser import watcher
from visor.tools import context_engine
from visor.tools.fusion import expand_and_fuse, reciprocal_rank_fusion


@pytest.fixture
def project(tmp_path, test_db, monkeypatch):
    """Return a function that indexes ``{relative path: source}`` lexically."""
    monkeypatch.setenv("VISOR_RETRIEVAL_MODE", "lexical")
    monkeypatch.setattr(watcher, "db_client", test_db)
    test_db.workspace_root = str(tmp_path)
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n", "utf-8")

    def index(files):
        for relative, source in files.items():
            path = tmp_path / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf-8")
        watcher.index_workspace(str(tmp_path))
        return test_db

    return index


def _names(result):
    return [node["name"] for node in result["context"]]


@pytest.mark.parametrize(
    ("suite", "metric", "floor"),
    [
        # 0.0 before import expansion.
        ("adversarial", "recall_at_3", 1.0),
        # 0.51 and 0.76 before code-body search. The floors leave slack because
        # this suite indexes the working tree, which changes with every commit.
        ("pilot", "recall_at_5", 0.6),
        ("pilot", "recall", 0.8),
    ],
)
def test_benchmark_recall_floor(suite, metric, floor, monkeypatch):
    monkeypatch.setattr(VectorDBClient, "_instance", None)
    client = VectorDBClient()
    for module in ("visor.db.client", "visor.tools.context_engine"):
        monkeypatch.setattr(f"{module}.db_client", client)
    monkeypatch.setattr(watcher, "db_client", client)

    result = run_suite(suite)

    assert result["mean"][metric] >= floor, result["tasks"]


def test_words_only_in_the_code_body_are_searchable(project):
    db = project(
        {
            "a.py": "def handler():\n    throttle = 'exponential'\n    return throttle\n",
            "b.py": "def other():\n    return 1\n",
        }
    )
    assert [hit["name"] for hit in db.search_lexical("exponential")] == ["handler"]


def test_reindexing_replaces_the_searchable_body(project, tmp_path):
    db = project({"a.py": "def handler():\n    return 'before'\n"})
    (tmp_path / "a.py").write_text("def handler():\n    return 'after'\n", "utf-8")
    watcher.index_file(str(tmp_path / "a.py"), skip_changelog=True)

    assert db.search_lexical("before") == []
    assert db.search_lexical("after")


def test_camel_case_matches_in_both_directions(project):
    db = project(
        {"a.ts": "export function getUserProfile() {\n  return loadFromCache();\n}\n"}
    )
    for query in ("getUserProfile", "user profile", "get_user_profile", "cache"):
        assert [hit["name"] for hit in db.search_lexical(query)][:1] == [
            "getUserProfile"
        ], query


def test_workspace_location_does_not_match_queries(project, tmp_path):
    db = project({"a.py": "def handler():\n    return 1\n"})
    assert db.search_lexical(tmp_path.name) == []


def test_query_terms_drop_stopwords_unless_nothing_is_left():
    assert query_terms("How does the retry work, retry?") == ["retry", "work"]
    assert query_terms("what is this") == ["what", "is", "this"]
    assert fts_match_expression('"*()') == ""
    assert split_identifiers("parseHTTPResponse2Json") == "parse HTTP Response2 Json"


def test_called_symbol_of_an_imported_file_is_added_with_a_reason(project):
    project(
        {
            "api.py": "from core import settle\n\ndef invoice_total(items):\n"
            "    return settle(sum(items))\n",
            "core.py": "def first():\n    return 0\n\ndef second():\n    return 0\n\n"
            "def settle(value):\n    return int(value)\n",
        }
    )
    result = context_engine.build_context("invoice total")

    assert "settle" in _names(result)
    node = next(node for node in result["context"] if node["name"] == "settle")
    assert node["retrieval"] == "graph"
    assert "fusion" not in node
    reasons = result["debug"]["reasoning"][str(node["id"])]
    assert "Imported by a top search hit" in reasons
    assert result["debug"]["scores"][str(node["id"])]["embedding"] == 0.0


def test_import_neighbors_stay_within_a_quarter_of_the_results(project):
    files = {f"dep{i}.py": f"def dep{i}():\n    return {i}\n" for i in range(12)}
    files["api.py"] = (
        "\n".join(f"from dep{i} import dep{i}" for i in range(12))
        + "\n\ndef invoice():\n    return 1\n"
    )
    files |= {f"m{i}.py": f"def invoice_{i}():\n    return 1\n" for i in range(20)}
    db = project(files)

    hits = db.search_lexical("invoice", limit=8)
    fused = expand_and_fuse(db.conn, hits, 8)

    assert len(fused) == 8
    assert sum(node["retrieval"] == "graph" for node in fused) <= 2
    # Too small a request leaves no room for neighbors.
    assert all(n["retrieval"] == "lexical" for n in expand_and_fuse(db.conn, hits, 3))


def test_rank_fusion_rewards_agreement():
    a, b, c = ({"id": name} for name in "abc")
    merged = reciprocal_rank_fusion([a, b], [b, c], limit=3)
    assert [node["id"] for node in merged] == ["b", "a", "c"]
    assert merged[0]["fusion"] == 1.0
    assert reciprocal_rank_fusion([], [], limit=3) == []


def test_index_from_an_older_version_stays_searchable_and_asks_for_a_rebuild(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("VISOR_RETRIEVAL_MODE", "lexical")
    path = tmp_path / "graph.db"
    old = sqlite3.connect(path)
    old.executescript(
        """
        CREATE TABLE code_nodes (
            id INTEGER PRIMARY KEY AUTOINCREMENT, file_path TEXT NOT NULL,
            node_type TEXT NOT NULL, name TEXT NOT NULL, docstring TEXT,
            start_line INTEGER, end_line INTEGER, file_hash TEXT
        );
        INSERT INTO code_nodes VALUES (1,'/w/a.py','function','run_job','',1,2,'h');
        CREATE VIRTUAL TABLE fts_code_nodes USING fts5(file_path, name, docstring);
        INSERT INTO fts_code_nodes(rowid, file_path, name, docstring)
            VALUES (1, '/w/a.py', 'run_job', '');
        CREATE TABLE index_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO index_metadata VALUES
            ('version','3'), ('status','ready'), ('retrieval_mode','lexical');
        """
    )
    old.commit()
    old.close()

    monkeypatch.setattr(VectorDBClient, "_instance", None)
    client = VectorDBClient(db_path=str(path))

    assert [hit["name"] for hit in client.search_lexical("run job")] == ["run_job"]
    assert client.index_needs_rebuild() is True
