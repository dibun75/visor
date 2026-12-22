"""Import-graph expansion and rank fusion for context candidates.

A search only finds symbols that share words with the query. The cause of a bug
often sits one import away in a file that shares none, so the direct imports of
the top hits are added as candidates and merged with the search ranking.
"""

from __future__ import annotations

from typing import Any

RRF_K = 60  # Conventional constant; damps the lead of the very first ranks.
SEED_FILES = 3  # Follow imports only from the most relevant files.
SYMBOLS_PER_FILE = 2
NEIGHBOR_SHARE = 4  # At most one in this many candidates comes from imports.


def _distinct_files(candidates: list[dict[str, Any]], limit: int) -> list[str]:
    return list(dict.fromkeys(node["file_path"] for node in candidates))[:limit]


def import_neighbors(
    conn, candidates: list[dict[str, Any]], limit: int
) -> list[dict[str, Any]]:
    """Return symbols from files imported by the top hits, closest hits first.

    Symbols that the importing file calls come before the rest of the file.
    Files already present in ``candidates`` are skipped.
    """
    present = {node["file_path"] for node in candidates}
    neighbors: list[dict[str, Any]] = []
    for seed in _distinct_files(candidates, SEED_FILES):
        targets = conn.execute(
            """
            SELECT DISTINCT to_node FROM edges
            WHERE from_node = ? AND relation_type = 'IMPORTS'
              AND resolution = 'internal'
            ORDER BY to_node
            """,
            (seed,),
        ).fetchall()
        for (target,) in targets:
            if target in present:
                continue
            present.add(target)
            rows = conn.execute(
                """
                SELECT n.id, n.file_path, n.node_type, n.name, n.docstring,
                       n.start_line, n.end_line,
                       EXISTS (
                           SELECT 1 FROM edges e
                           WHERE e.from_node = ? AND e.relation_type = 'CALLS'
                             AND e.target_symbol = n.name
                       ) AS called
                FROM code_nodes n
                WHERE n.file_path = ? AND n.node_type != 'import'
                ORDER BY called DESC, n.start_line, n.id
                LIMIT ?
                """,
                (seed, target, SYMBOLS_PER_FILE),
            ).fetchall()
            for row in rows:
                neighbors.append(
                    {
                        "id": row[0],
                        "file_path": row[1],
                        "node_type": row[2],
                        "name": row[3],
                        "docstring": row[4] or "",
                        "start_line": row[5],
                        "end_line": row[6],
                        "retrieval": "graph",
                        "_called": bool(row[7]),
                    }
                )
    # Stable sort: called symbols first, otherwise keep seed order.
    neighbors.sort(key=lambda node: not node.pop("_called"))
    return neighbors[:limit]


def reciprocal_rank_fusion(
    *rankings: list[dict[str, Any]], limit: int
) -> list[dict[str, Any]]:
    """Merge rankings by summing ``1 / (k + rank)``; no model involved.

    Each returned node carries ``fusion``, its score relative to the best one.
    Ties keep the order of the rankings as passed.
    """
    scores: dict[Any, float] = {}
    nodes: dict[Any, dict[str, Any]] = {}
    for ranking in rankings:
        for rank, node in enumerate(ranking, start=1):
            scores[node["id"]] = scores.get(node["id"], 0.0) + 1.0 / (RRF_K + rank)
            nodes.setdefault(node["id"], node)
    ordered = sorted(nodes, key=lambda node_id: -scores[node_id])[:limit]
    if not ordered:
        return []
    best = scores[ordered[0]]
    return [
        {**nodes[node_id], "fusion": round(scores[node_id] / best, 4)}
        for node_id in ordered
    ]


def expand_and_fuse(
    conn, candidates: list[dict[str, Any]], max_results: int
) -> list[dict[str, Any]]:
    """Merge search hits with their import neighbors within ``max_results``."""
    neighbors = import_neighbors(conn, candidates, max_results // NEIGHBOR_SHARE)
    kept = candidates[: max_results - len(neighbors)]
    return reciprocal_rank_fusion(kept, neighbors, limit=max_results)
