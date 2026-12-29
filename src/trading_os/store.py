from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Protocol

from trading_os.domain import jsonable


class AuditStore(Protocol):
    def reset(self) -> None: ...

    def start_run(self, run_id: str) -> None: ...

    def append(
        self,
        run_id: str,
        event_timestamp: str,
        kind: str,
        payload: Any,
    ) -> None: ...

    def recent(self, limit: int = 100) -> list[dict[str, Any]]: ...


class InMemoryAuditStore:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self._sequence = 0

    def reset(self) -> None:
        self.events.clear()
        self._sequence = 0

    def start_run(self, run_id: str) -> None:
        self._sequence = 0

    def append(
        self,
        run_id: str,
        event_timestamp: str,
        kind: str,
        payload: Any,
    ) -> None:
        self._sequence += 1
        self.events.append(
            {
                "event_index": self._sequence,
                "run_id": run_id,
                "event_timestamp": event_timestamp,
                "kind": kind,
                "payload": jsonable(payload),
            }
        )

    def recent(self, limit: int = 100) -> list[dict[str, Any]]:
        return list(self.events[-limit:])


class DuckDbAuditStore:
    def __init__(self, path: str | Path) -> None:
        try:
            import duckdb
        except ImportError as exc:
            raise RuntimeError(
                "DuckDB is not installed. Run scripts/01_setup.ps1 first."
            ) from exc

        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = duckdb.connect(str(self.path))
        self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_events (
                global_index BIGINT,
                event_index BIGINT,
                run_id VARCHAR,
                event_timestamp VARCHAR,
                kind VARCHAR,
                payload_json VARCHAR
            )
            """
        )
        self._event_sequence = 0
        result = self._connection.execute(
            "SELECT COALESCE(MAX(global_index), 0) FROM audit_events"
        ).fetchone()
        self._global_sequence = int(result[0])

    def reset(self) -> None:
        self._connection.execute("DELETE FROM audit_events")
        self._event_sequence = 0
        self._global_sequence = 0

    def start_run(self, run_id: str) -> None:
        self._event_sequence = 0

    def append(
        self,
        run_id: str,
        event_timestamp: str,
        kind: str,
        payload: Any,
    ) -> None:
        self._event_sequence += 1
        self._global_sequence += 1
        payload_json = json.dumps(
            jsonable(payload),
            sort_keys=True,
            separators=(",", ":"),
        )
        self._connection.execute(
            """
            INSERT INTO audit_events
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                self._global_sequence,
                self._event_sequence,
                run_id,
                event_timestamp,
                kind,
                payload_json,
            ],
        )

    def recent(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT event_index, run_id, event_timestamp, kind, payload_json
            FROM audit_events
            ORDER BY global_index DESC
            LIMIT ?
            """,
            [limit],
        ).fetchall()
        return [
            {
                "event_index": int(row[0]),
                "run_id": row[1],
                "event_timestamp": row[2],
                "kind": row[3],
                "payload": json.loads(row[4]),
            }
            for row in reversed(rows)
        ]

