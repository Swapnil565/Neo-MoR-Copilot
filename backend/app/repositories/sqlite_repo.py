"""
Layer 9: Parameterized SQLite persistence repository for copilot runs,
saved strategies, and multi-turn conversation state.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


class SqliteRunRepository:
    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        if db_path is None:
            data_dir = Path(__file__).resolve().parents[3] / ".data"
            data_dir.mkdir(parents=True, exist_ok=True)
            resolved = data_dir / "mor_copilot.sqlite"
        else:
            resolved = Path(db_path)
            if str(db_path) != ":memory:":
                resolved.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = resolved
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS copilot_runs (
                    run_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    model_used TEXT NOT NULL,
                    symbol TEXT,
                    strategy_name TEXT,
                    guardrail_status TEXT NOT NULL,
                    total_steps INTEGER NOT NULL,
                    total_duration_ms INTEGER NOT NULL,
                    response_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_copilot_runs_created_at
                    ON copilot_runs (created_at DESC);

                CREATE TABLE IF NOT EXISTS saved_strategies (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    name TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    strategy_name TEXT NOT NULL,
                    notes TEXT NOT NULL,
                    is_defined_risk INTEGER NOT NULL,
                    max_profit_inr REAL,
                    max_loss_inr REAL,
                    estimated_margin_inr REAL NOT NULL,
                    probability_of_profit_pct REAL NOT NULL,
                    dte REAL NOT NULL,
                    spot REAL NOT NULL,
                    lot_size INTEGER NOT NULL,
                    iv_pct REAL NOT NULL,
                    strategy_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_saved_strategies_created_at
                    ON saved_strategies (created_at DESC);

                CREATE TABLE IF NOT EXISTS conversations (
                    conversation_id TEXT PRIMARY KEY,
                    updated_at TEXT NOT NULL,
                    state_json TEXT NOT NULL,
                    turns_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_conversations_updated_at
                    ON conversations (updated_at DESC);
                """
            )
            conn.commit()

    def save_run(self, response: dict[str, Any], total_duration_ms: int) -> None:
        intent = response.get("intent") or {}
        market = response.get("market") or {}
        recommended = response.get("recommended_strategy") or {}
        symbol = intent.get("symbol") or market.get("symbol")
        strategy_name = recommended.get("strategy_name")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO copilot_runs (
                    run_id, created_at, prompt, mode, model_used, symbol,
                    strategy_name, guardrail_status, total_steps,
                    total_duration_ms, response_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    response["run_id"],
                    datetime.now(timezone.utc).isoformat(),
                    response["prompt"],
                    response["mode"],
                    response["model_used"],
                    symbol,
                    strategy_name,
                    response["guardrails"]["overall_status"],
                    len(response.get("trace", [])),
                    max(0, int(round(total_duration_ms))),
                    json.dumps(response),
                ),
            )
            conn.commit()

    def list_runs(self, limit: int = 50, search: str = "") -> list[dict[str, Any]]:
        bounded = max(1, min(200, int(limit)))
        trimmed = search.strip()
        with self._connect() as conn:
            if trimmed:
                pattern = f"%{trimmed}%"
                rows = conn.execute(
                    """
                    SELECT run_id, created_at, prompt, mode, model_used, symbol,
                           strategy_name, guardrail_status, total_steps, total_duration_ms
                    FROM copilot_runs
                    WHERE prompt LIKE ? OR COALESCE(symbol, '') LIKE ? OR COALESCE(strategy_name, '') LIKE ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (pattern, pattern, pattern, bounded),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT run_id, created_at, prompt, mode, model_used, symbol,
                           strategy_name, guardrail_status, total_steps, total_duration_ms
                    FROM copilot_runs
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (bounded,),
                ).fetchall()
            return [dict(r) for r in rows]

    def get_run(self, run_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT response_json FROM copilot_runs WHERE run_id = ? LIMIT 1",
                (run_id,),
            ).fetchone()
            return json.loads(row["response_json"]) if row else None

    def delete_run(self, run_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM copilot_runs WHERE run_id = ?", (run_id,))
            conn.commit()
            return cur.rowcount > 0

    def count_runs(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS count FROM copilot_runs").fetchone()
            return int(row["count"]) if row else 0

    def save_strategy(
        self,
        *,
        id: str,
        name: str,
        notes: str,
        strategy: dict[str, Any],
    ) -> dict[str, Any]:
        created_at = datetime.now(timezone.utc).isoformat()
        strategy_json = json.dumps(strategy)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO saved_strategies (
                    id, created_at, name, symbol, strategy_name, notes,
                    is_defined_risk, max_profit_inr, max_loss_inr,
                    estimated_margin_inr, probability_of_profit_pct,
                    dte, spot, lot_size, iv_pct, strategy_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    id,
                    created_at,
                    name,
                    strategy["symbol"],
                    strategy["strategy_name"],
                    notes,
                    1 if strategy["is_defined_risk"] else 0,
                    strategy.get("max_profit_inr"),
                    strategy.get("max_loss_inr"),
                    strategy["estimated_margin_inr"],
                    strategy["probability_of_profit_pct"],
                    strategy["dte"],
                    strategy["spot"],
                    strategy["lot_size"],
                    strategy["avg_iv_pct"],
                    strategy_json,
                ),
            )
            conn.commit()
        return {
            "id": id,
            "created_at": created_at,
            "name": name,
            "symbol": strategy["symbol"],
            "strategy_name": strategy["strategy_name"],
            "notes": notes,
            "is_defined_risk": bool(strategy["is_defined_risk"]),
            "max_profit_inr": strategy.get("max_profit_inr"),
            "max_loss_inr": strategy.get("max_loss_inr"),
            "estimated_margin_inr": strategy["estimated_margin_inr"],
            "probability_of_profit_pct": strategy["probability_of_profit_pct"],
            "dte": strategy["dte"],
            "spot": strategy["spot"],
            "lot_size": strategy["lot_size"],
            "iv_pct": strategy["avg_iv_pct"],
            "strategy_json": strategy_json,
        }

    def list_saved_strategies(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, created_at, name, symbol, strategy_name, notes,
                       is_defined_risk, max_profit_inr, max_loss_inr,
                       estimated_margin_inr, probability_of_profit_pct,
                       dte, spot, lot_size, iv_pct, strategy_json
                FROM saved_strategies
                ORDER BY created_at DESC
                LIMIT 100
                """
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["is_defined_risk"] = bool(d["is_defined_risk"])
                out.append(d)
            return out

    def delete_saved_strategy(self, strategy_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM saved_strategies WHERE id = ?", (strategy_id,))
            conn.commit()
            return cur.rowcount > 0

    def count_saved_strategies(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS count FROM saved_strategies").fetchone()
            return int(row["count"]) if row else 0

    def get_conversation(self, conversation_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT conversation_id, state_json, turns_json
                FROM conversations
                WHERE conversation_id = ?
                LIMIT 1
                """,
                (conversation_id,),
            ).fetchone()
            if not row:
                return None
            try:
                return {
                    "conversation_id": row["conversation_id"],
                    "state": json.loads(row["state_json"]),
                    "turns": json.loads(row["turns_json"]),
                }
            except Exception:
                return None

    def save_conversation(self, record: dict[str, Any]) -> None:
        bounded_turns = list(record.get("turns") or [])[-20:]
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO conversations (
                    conversation_id, updated_at, state_json, turns_json
                ) VALUES (?, ?, ?, ?)
                """,
                (
                    record["conversation_id"],
                    datetime.now(timezone.utc).isoformat(),
                    json.dumps(record["state"]),
                    json.dumps(bounded_turns),
                ),
            )
            conn.commit()

    def delete_conversation(self, conversation_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM conversations WHERE conversation_id = ?",
                (conversation_id,),
            )
            conn.commit()
            return cur.rowcount > 0


run_repository = SqliteRunRepository()
