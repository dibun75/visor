"""
V.I.S.O.R. Context Intelligence Engine
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Builds ranked, compressed context payloads from a user query using a
multi-signal relevance scoring formula. This is the core innovation that
separates V.I.S.O.R. from a simple code indexer.

Pipeline:
    User Query
        → Skill Resolution (optional strategy override)
        → Lexical Search (default) or Semantic Search (opt-in)
        → Dependency Expansion (imports of the top hits, merged by rank fusion)
        → Relevance Scoring (weighted multi-signal)
        → Explainable Reasoning (per-node justification)
        → Context Compression (token budget enforcement)
        → Token Metrics + Prompt Export
        → Final payload ready for LLM injection
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import List, Dict, Any, Optional

import networkx as nx

from visor.db.client import db_client
from visor.db.embeddings import embedder, semantic_enabled, retrieval_mode
from visor.db.lexical import query_terms
from visor.tools.fusion import expand_and_fuse

# ---------------------------------------------------------------------------
# Scoring weights (tunable intent profiles)
# ---------------------------------------------------------------------------

INTENT_PROFILES = {
    "DEFAULT": {"exact": 1.0, "same": 0.7, "embed": 0.5, "dep": 0.3, "recency": 0.2},
    "BUG_FIX": {"exact": 1.0, "same": 1.5, "embed": 0.4, "dep": 1.2, "recency": 1.0},
    "REFACTOR": {"exact": 1.5, "same": 0.5, "embed": 0.3, "dep": 1.5, "recency": 0.1},
    "EXPLAIN": {"exact": 0.8, "same": 0.2, "embed": 1.5, "dep": 0.5, "recency": 0.0},
}

# Weight of the merged search/import rank. Without it, hits that share the other
# signals would fall back to alphabetical order and lose their search ranking.
RANK_WEIGHT = 1.0

MAX_CONTEXT_TOKENS = 8_000  # Conservative budget to avoid overflows

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_ctx_graph_cache: nx.DiGraph | None = None
_ctx_graph_cache_key: tuple[str, int, int] | None = None


def _load_edges_graph() -> nx.DiGraph:
    """Load edges from the DB into a lightweight DiGraph for hop-distance queries."""
    G = nx.DiGraph()
    cursor = db_client.conn.cursor()
    cursor.execute(
        "SELECT from_node, to_node FROM edges "
        "WHERE relation_type = 'IMPORTS' AND resolution = 'internal'"
    )
    for from_n, to_n in cursor.fetchall():
        G.add_edge(from_n, to_n)
    return G


def _get_cached_edges_graph() -> nx.DiGraph:
    """Returns a cached edges graph, rebuilding only when edges change."""
    global _ctx_graph_cache, _ctx_graph_cache_key
    db_client.conn.commit()
    cursor = db_client.conn.cursor()
    cursor.execute(
        "SELECT COUNT(*) FROM edges "
        "WHERE relation_type = 'IMPORTS' AND resolution = 'internal'"
    )
    current_count = cursor.fetchone()[0]
    cache_key = (db_client.workspace_hash, db_client.graph_revision, current_count)
    if _ctx_graph_cache is None or cache_key != _ctx_graph_cache_key:
        _ctx_graph_cache = _load_edges_graph()
        _ctx_graph_cache_key = cache_key
    return _ctx_graph_cache


def _estimate_tokens(text: str) -> int:
    """Rough token estimate: ~4 chars per token."""
    return max(1, len(text) // 4)


def _read_snippet(
    file_path: str, start_line: int, end_line: int, max_lines: int = 40
) -> str:
    """Read a limited code snippet directly from the file to compress token budgets."""
    try:
        if not os.path.isfile(file_path):
            return ""
        with open(file_path, "r", encoding="utf-8") as f:
            lines = f.readlines()

        # Tree-sitter locations are persisted as 1-based, inclusive line numbers.
        if start_line < 1 or end_line < start_line:
            return ""
        target_lines = lines[start_line - 1 : end_line]
        if len(target_lines) > max_lines:
            # Keep first N/2 and last N/2 lines
            half = max_lines // 2
            top = target_lines[:half]
            bottom = target_lines[-half:]
            return (
                "".join(top)
                + f"\n... [{len(target_lines) - max_lines} lines truncated] ...\n"
                + "".join(bottom)
            )
        return "".join(target_lines)
    except Exception:
        return ""


def _classify_intent(query: str) -> str:
    """Fast heuristic intent scanner mapping a natural language query to a Reasoning Profile."""
    q = query.lower()

    if any(
        k in q for k in ["bug", "fix", "error", "crash", "issue", "exception", "trace"]
    ):
        return "BUG_FIX"

    if any(
        k in q
        for k in ["refactor", "restructure", "clean", "extract", "move", "rename"]
    ):
        return "REFACTOR"

    if any(
        k in q
        for k in [
            "explain",
            "how does",
            "what is",
            "architecture",
            "overview",
            "show me",
        ]
    ):
        return "EXPLAIN"

    return "DEFAULT"


def _generate_reasoning(
    signals: Dict[str, float], retrieval: str = "semantic"
) -> List[str]:
    """Generate human-readable reasoning for why a node was selected."""
    lexical = retrieval in ("lexical", "graph")
    reasons = []
    if signals.get("exact_match", 0) > 0:
        reasons.append("Matched query token in symbol name")
    if signals.get("proximity", 0) > 0:
        if lexical:
            reasons.append("Co-located in same file as top lexical hit")
        else:
            reasons.append("Co-located in same file as top semantic hit")
    if signals.get("dependency", 0) > 0:
        reasons.append("Reachable via dependency chain")
    if signals.get("recency", 0) > 0:
        reasons.append("Recently modified file (boosted)")
    feedback = signals.get("feedback", 0)
    if feedback > 0:
        reasons.append("Boosted by prior developer feedback for a similar query")
    elif feedback < 0:
        reasons.append("Reduced by prior developer feedback for a similar query")
    if not lexical and signals.get("embedding", 0) > 0:
        reasons.append(f"Semantic similarity (score: {signals['embedding']})")
    if retrieval == "graph":
        reasons.append("Imported by a top search hit")
    if reasons:
        return reasons
    return ["Lexical match"] if lexical else ["Baseline semantic match"]


def _score_node(
    node: Dict[str, Any],
    query_tokens: List[str],
    anchor_file: str,
    anchor_embedding_distance: float,
    hop_map: Dict[str, int],
    recency_map: Dict[str, float],
    weights: Dict[str, float],
) -> tuple[float, Dict[str, float]]:
    """
    Compute a relevance score for a single code node.

    Signals:
        exact_match     — name token overlap with query
        same_file       — same file as the first retrieval hit
        embedding_sim   — inverted cosine distance in semantic mode; zero in lexical mode
        dependency_dist — inverse hop count from anchor file
        recency         — time-decayed modification freshness
        rank            — position after merging search hits and import neighbors
    """
    name_lower = node["name"].lower()
    exact = 1.0 if any(t in name_lower for t in query_tokens) else 0.0

    same_file = 1.0 if node["file_path"] == anchor_file else 0.0

    # Semantic distance is an L2 distance on unit vectors, range [0, 2].
    # Invert it so closer = higher score. Lexical hits have no vector distance;
    # a missing or placeholder distance must not become an embedding score.
    # Dropping that constant offset does not reorder lexical candidates.
    # Import neighbors were never compared with the query, so they have none either.
    if node.get("retrieval") in ("lexical", "graph"):
        embedding_sim = 0.0
    else:
        raw_dist = node.get("distance", 1.0)
        embedding_sim = max(0.0, 1.0 - (raw_dist / 2.0))

    # Dependency: BFS hop count from anchor file to this node's file.
    hops = hop_map.get(node["file_path"], None)
    if hops is None:
        dep_score = 0.0
    else:
        # 0 hops (same node) = 1.0; each additional hop halves the score
        dep_score = 1.0 / (1.0 + hops)

    # Recency: derived from file_changelog timestamps
    recency = recency_map.get(node["file_path"], 0.0)

    final_score = (
        weights["exact"] * exact
        + weights["same"] * same_file
        + weights["embed"] * embedding_sim
        + weights["dep"] * dep_score
        + weights.get("recency", 0.0) * recency
        + RANK_WEIGHT * node.get("fusion", 0.0)
    )

    debug_signals = {
        "final": round(final_score, 4),
        "exact_match": round(weights["exact"] * exact, 4),
        "proximity": round(weights["same"] * same_file, 4),
        "embedding": round(weights["embed"] * embedding_sim, 4),
        "dependency": round(weights["dep"] * dep_score, 4),
        "recency": round(weights.get("recency", 0.0) * recency, 4),
        "rank": round(RANK_WEIGHT * node.get("fusion", 0.0), 4),
    }

    return final_score, debug_signals


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def build_context(
    query: str, max_results: int = 20, skill_name: Optional[str] = None
) -> Dict[str, Any]:
    """
    Build a ranked, token-budget-aware context payload for the given query.

    Args:
        query:        Natural language question or task description.
        max_results:  Maximum candidates to retrieve from the active backend.
        skill_name:   Optional skill name to apply strategy overrides.

    Returns:
        A dict with keys:
            ``context``     — Ranked list of relevant code nodes.
            ``debug``       — Intent, skill, per-node scores and reasoning.
            ``metrics``     — Token optimization stats.
            ``prompt_ready``— Pre-formatted text ready for AI injection.
            ``query``       — Echo of the input query.
            ``total_tokens``— Estimated token count of the payload.
            ``truncated``   — True if budget forced truncation.
    """
    db_client.conn.commit()

    # 1. Resolve skill strategy
    active_skill = None
    skill_strategy = None
    if skill_name:
        skill_data = db_client.get_skill_by_name(skill_name)
        if skill_data and skill_data.get("strategy"):
            active_skill = skill_data["name"]
            skill_strategy = skill_data["strategy"]

    # 2. Intent is fixed before retrieval so feedback can use the same profile.
    query_tokens = [term.lower() for term in query_terms(query) if len(term) > 2]
    intent = _classify_intent(query)
    if skill_strategy:
        override_intent = skill_strategy.get("intent_override")
        if override_intent and override_intent in INTENT_PROFILES:
            intent = override_intent

    # 3. Retrieval — lexical by default; semantic is explicit opt-in.
    if semantic_enabled():
        candidates = db_client.search_similar(embedder.encode(query), limit=max_results)
    else:
        candidates = db_client.search_lexical(query, limit=max_results)

    candidates = expand_and_fuse(db_client.conn, candidates, max_results)

    from visor.feedback import applicable_feedback, inject_missing_candidates

    feedback_rows = applicable_feedback(query, intent)
    candidates = inject_missing_candidates(candidates, feedback_rows)
    feedback_by_path = {row["absolute_path"]: row for row in feedback_rows}

    if not candidates:
        return {
            "context": [],
            "debug": {
                "intent": "DEFAULT",
                "skill": active_skill,
                "retrieval_mode": retrieval_mode(),
                "scores": {},
                "reasoning": {},
            },
            "metrics": {
                "estimated_tokens_without": 0,
                "estimated_tokens_with": 0,
                "reduction_percent": 0,
            },
            "prompt_ready": "",
            "query": query,
            "total_tokens": 0,
            "truncated": False,
        }

    # 3. Anchor context — first retrieved hit
    anchor_file = candidates[0]["file_path"]
    anchor_dist = candidates[0].get("distance", 0.0)

    # 4. Compute hop map from anchor file using BFS (max depth 5)
    G = _get_cached_edges_graph()
    hop_map: Dict[str, int] = {}
    if G.has_node(anchor_file):
        for target, hops in nx.single_source_shortest_path_length(
            G, anchor_file, cutoff=5
        ).items():
            hop_map[target] = hops

    # 5. Apply skill strategy overrides. Intent was resolved before retrieval.
    weights = dict(INTENT_PROFILES[intent])  # Copy so we don't mutate global

    if skill_strategy:
        scoring_bias = skill_strategy.get("scoring_bias", {})
        for key, value in scoring_bias.items():
            if key in weights:
                weights[key] = value

    # 7. Get file recencies to integrate drift / recency
    all_files = list(set(n["file_path"] for n in candidates))
    recency_map = db_client.get_recency_map(all_files)

    # 8. Score every candidate
    scored: List[Dict[str, Any]] = []
    debug_scores = {}
    debug_reasoning = {}
    applied_ids: list[str] = []
    for node in candidates:
        score, signals = _score_node(
            node, query_tokens, anchor_file, anchor_dist, hop_map, recency_map, weights
        )
        try:
            resolved_path = str(Path(node["file_path"]).resolve())
        except OSError:
            resolved_path = node["file_path"]
        feedback = feedback_by_path.get(resolved_path)
        adjustment = float(feedback["adjustment"]) if feedback else 0.0
        if feedback and feedback["id"] not in applied_ids:
            applied_ids.append(feedback["id"])
        score += adjustment
        signals["feedback"] = round(adjustment, 4)
        signals["final"] = round(score, 4)
        scored.append(
            {
                **{key: value for key, value in node.items() if key != "fusion"},
                "relevance_score": round(score, 4),
            }
        )
        node_id = str(node.get("id", "unknown"))
        debug_scores[node_id] = signals
        debug_reasoning[node_id] = _generate_reasoning(
            signals, retrieval=node.get("retrieval") or retrieval_mode()
        )

    from visor.feedback import mark_feedback_applied

    mark_feedback_applied(applied_ids)

    # 9. Sort by score, then by stable path, symbol, and id.
    scored.sort(
        key=lambda node: (
            -node["relevance_score"],
            node.get("file_path") or "",
            node.get("name") or "",
            str(node.get("id") or ""),
        )
    )

    # 10. Estimate raw token cost (without V.I.S.O.R.) — full file approach
    estimated_without = 0
    seen_files = set()
    for node in scored:
        fp = node["file_path"]
        if fp not in seen_files:
            seen_files.add(fp)
            try:
                if os.path.isfile(fp):
                    estimated_without += _estimate_tokens(
                        open(fp, "r", encoding="utf-8").read()
                    )
            except Exception:
                estimated_without += 500  # Fallback estimate

    # 11. Token budget enforcement + precision snippet injection
    budget = MAX_CONTEXT_TOKENS
    payload: List[Dict[str, Any]] = []
    prompt_parts: List[str] = []
    truncated = False

    for node in scored:
        # Instead of generic docstrings, extract precise compressed snippet bounds!
        sl, el = node.get("start_line", -1), node.get("end_line", -1)
        if sl >= 0 and el >= 0:
            snippet = _read_snippet(node["file_path"], sl, el, max_lines=40)
            node["code_snippet"] = snippet
            # drop docstring string to save JSON space
            node.pop("docstring", None)
            cost_text = snippet
        else:
            cost_text = node.get("docstring", "")

        cost = _estimate_tokens(f"{node['file_path']}:{node['name']} — {cost_text}")
        if budget - cost < 0:
            truncated = True
            break
        budget -= cost
        payload.append(node)
        prompt_parts.append(
            f"// {node['file_path']}:{node.get('start_line', '?')}-{node.get('end_line', '?')} ({node['name']})\n{cost_text}"
        )

    # 12. Compute final metrics
    estimated_with = MAX_CONTEXT_TOKENS - budget
    reduction = (
        round((1.0 - (estimated_with / max(estimated_without, 1))) * 100, 1)
        if estimated_without > 0
        else 0
    )

    # 13. Filter debug data to only payload nodes
    payload_ids = {str(n.get("id")) for n in payload}

    return {
        "context": payload,
        "debug": {
            "intent": intent,
            "skill": active_skill,
            "retrieval_mode": retrieval_mode(),
            "scores": {k: v for k, v in debug_scores.items() if k in payload_ids},
            "reasoning": {k: v for k, v in debug_reasoning.items() if k in payload_ids},
        },
        "metrics": {
            "estimated_tokens_without": estimated_without,
            "estimated_tokens_with": estimated_with,
            "reduction_percent": reduction,
        },
        "prompt_ready": "\n\n".join(prompt_parts),
        "query": query,
        "total_tokens": estimated_with,
        "truncated": truncated,
    }
