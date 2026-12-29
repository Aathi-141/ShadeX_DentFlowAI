"""Resilient database layer: Supabase PostgREST with automatic in-memory fallback."""

import logging
from typing import Any

import httpx

from app.core.config import settings
from app.core.seed import build_memory_store

logger = logging.getLogger("dentflow.db")
logging.basicConfig(level=logging.INFO)


class DentFlowDB:
    def __init__(self) -> None:
        self._memory: dict[str, list[dict[str, Any]]] = build_memory_store()
        self.db_mode: str = "supabase" if settings.has_supabase else "memory"

        if self.db_mode == "memory":
            logger.warning(
                "SUPABASE_URL or SUPABASE_KEY is missing — running in-memory fallback store "
                "with %d seeded patients and %d seeded procedures.",
                len(self._memory["patients"]),
                len(self._memory["fee_schedule"]),
            )
        else:
            logger.info("Supabase credentials detected — using Supabase PostgreSQL REST API.")

    def _headers(self, prefer: str = "return=representation") -> dict[str, str]:
        return {
            "apikey": settings.SUPABASE_KEY,
            "Authorization": f"Bearer {settings.SUPABASE_KEY}",
            "Content-Type": "application/json",
            "Prefer": prefer,
        }

    def _url(self, table: str) -> str:
        return f"{settings.SUPABASE_URL}/rest/v1/{table}"

    def list_rows(
        self, table: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        if self.db_mode == "supabase":
            try:
                params = {k: f"eq.{v}" for k, v in (filters or {}).items()}
                with httpx.Client(timeout=6.0) as client:
                    res = client.get(self._url(table), headers=self._headers(), params=params)
                    res.raise_for_status()
                    return res.json()
            except Exception as exc:
                logger.warning("Supabase GET %s failed (%s) — falling back to memory.", table, exc)

        rows = self._memory.get(table, [])
        if not filters:
            return [dict(r) for r in rows]
        return [
            dict(r)
            for r in rows
            if all(r.get(k) == v for k, v in filters.items())
        ]

    def get_row(self, table: str, pk_col: str, pk_val: str) -> dict[str, Any] | None:
        matches = self.list_rows(table, {pk_col: pk_val})
        return matches[0] if matches else None

    def insert_row(self, table: str, row: dict[str, Any]) -> dict[str, Any]:
        if self.db_mode == "supabase":
            try:
                with httpx.Client(timeout=6.0) as client:
                    res = client.post(self._url(table), headers=self._headers(), json=row)
                    res.raise_for_status()
                    data = res.json()
                    saved = data[0] if isinstance(data, list) and data else row
                    self._memory.setdefault(table, []).append(dict(saved))
                    return dict(saved)
            except Exception as exc:
                logger.warning("Supabase POST %s failed (%s) — saving to memory.", table, exc)

        self._memory.setdefault(table, []).append(dict(row))
        return dict(row)

    def update_row(
        self, table: str, pk_col: str, pk_val: str, patch: dict[str, Any]
    ) -> dict[str, Any] | None:
        if self.db_mode == "supabase":
            try:
                with httpx.Client(timeout=6.0) as client:
                    res = client.patch(
                        self._url(table),
                        headers=self._headers(),
                        params={pk_col: f"eq.{pk_val}"},
                        json=patch,
                    )
                    res.raise_for_status()
                    data = res.json()
                    if isinstance(data, list) and data:
                        updated = data[0]
                        for row in self._memory.get(table, []):
                            if row.get(pk_col) == pk_val:
                                row.update(updated)
                                break
                        return dict(updated)
            except Exception as exc:
                logger.warning("Supabase PATCH %s failed (%s) — updating memory.", table, exc)

        for row in self._memory.get(table, []):
            if row.get(pk_col) == pk_val:
                row.update(patch)
                return dict(row)
        return None

    def upsert_rows(
        self, table: str, pk_col: str, rows: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        if self.db_mode == "supabase":
            try:
                with httpx.Client(timeout=8.0) as client:
                    res = client.post(
                        self._url(table),
                        headers=self._headers("resolution=merge-duplicates,return=representation"),
                        json=rows,
                    )
                    res.raise_for_status()
            except Exception as exc:
                logger.warning("Supabase UPSERT %s failed (%s) — updating memory.", table, exc)

        store = self._memory.setdefault(table, [])
        index = {r.get(pk_col): r for r in store}
        for incoming in rows:
            key = incoming.get(pk_col)
            if key in index:
                index[key].update(incoming)
            else:
                store.append(dict(incoming))
        return [dict(r) for r in store]


db = DentFlowDB()
