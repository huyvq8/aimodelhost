from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from app.models import (
    AppearanceArchetype,
    AppearanceHistoryEntry,
    AppearanceStatus,
    HostStatus,
    VirtualHost,
    VirtualHostAppearance,
)


class SQLiteRepository:
    SCHEMA_VERSION = 2

    def __init__(self, db_path: str = "data/virtual_host.db") -> None:
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        try:
            self._init_and_migrate()
        except sqlite3.Error as exc:
            raise RuntimeError(f"SQLite initialization/migration failed for {db_path}: {exc}") from exc

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_and_migrate(self) -> None:
        with self._conn() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            row = conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()
            current = int(row["value"]) if row else 0

            migrations = [
                (1, self._migration_v1_base_tables),
                (2, self._migration_v2_trace_columns),
            ]
            for version, fn in migrations:
                if current < version:
                    fn(conn)
                    conn.execute(
                        "INSERT INTO schema_meta(key,value) VALUES('schema_version',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                        (str(version),),
                    )
                    current = version

            if current < self.SCHEMA_VERSION:
                raise RuntimeError(f"Database schema version {current} is below required {self.SCHEMA_VERSION}")

    @staticmethod
    def _migration_v1_base_tables(conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS hosts (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                voice_id TEXT NOT NULL,
                persona_json TEXT NOT NULL,
                behavior_json TEXT NOT NULL,
                schedule TEXT NOT NULL,
                status TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS archetypes (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                default_values_json TEXT NOT NULL,
                allowed_ranges_json TEXT NOT NULL,
                weighted_preferences_json TEXT NOT NULL,
                compatibility_hints_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS appearance_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                host_id TEXT NOT NULL,
                version INTEGER NOT NULL,
                status TEXT NOT NULL,
                is_current_draft INTEGER NOT NULL,
                is_current_published INTEGER NOT NULL,
                identity_json TEXT NOT NULL,
                appearance_json TEXT NOT NULL,
                rendering_json TEXT NOT NULL,
                constraints_json TEXT NOT NULL,
                published_at TEXT,
                last_validated_at TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(host_id) REFERENCES hosts(id)
            );

            CREATE TABLE IF NOT EXISTS appearance_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                host_id TEXT NOT NULL,
                changed_by TEXT NOT NULL,
                action TEXT NOT NULL,
                previous_snapshot_json TEXT,
                new_snapshot_json TEXT NOT NULL
            );
            """
        )

    @staticmethod
    def _migration_v2_trace_columns(conn: sqlite3.Connection) -> None:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(appearance_versions)").fetchall()}
        if "derived_from_archetype" not in cols:
            conn.execute("ALTER TABLE appearance_versions ADD COLUMN derived_from_archetype TEXT")

    def get_schema_version(self) -> int:
        with self._conn() as conn:
            row = conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()
            return int(row["value"]) if row else 0

    def list_hosts(self) -> list[VirtualHost]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM hosts ORDER BY id").fetchall()
            return [self._row_to_host(r) for r in rows]

    def get_host(self, host_id: str) -> VirtualHost | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM hosts WHERE id=?", (host_id,)).fetchone()
            return self._row_to_host(row) if row else None

    def upsert_host(self, host: VirtualHost) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO hosts(id,name,voice_id,persona_json,behavior_json,schedule,status)
                VALUES(?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                  name=excluded.name,
                  voice_id=excluded.voice_id,
                  persona_json=excluded.persona_json,
                  behavior_json=excluded.behavior_json,
                  schedule=excluded.schedule,
                  status=excluded.status
                """,
                (host.id, host.name, host.voice_id, json.dumps(host.persona.model_dump(mode="json")), json.dumps(host.behavior.model_dump(mode="json")), host.schedule, host.status.value),
            )

    def set_host_status(self, host_id: str, status: HostStatus) -> None:
        with self._conn() as conn:
            conn.execute("UPDATE hosts SET status=? WHERE id=?", (status.value, host_id))

    def save_archetype(self, archetype: AppearanceArchetype) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO archetypes(id,name,category,description,default_values_json,allowed_ranges_json,weighted_preferences_json,compatibility_hints_json)
                VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    category=excluded.category,
                    description=excluded.description,
                    default_values_json=excluded.default_values_json,
                    allowed_ranges_json=excluded.allowed_ranges_json,
                    weighted_preferences_json=excluded.weighted_preferences_json,
                    compatibility_hints_json=excluded.compatibility_hints_json
                """,
                (archetype.id, archetype.name, archetype.category.value, archetype.description, json.dumps(archetype.default_values), json.dumps(archetype.allowed_ranges), json.dumps(archetype.weighted_preferences), json.dumps(archetype.compatibility_hints)),
            )

    def list_archetypes(self) -> list[AppearanceArchetype]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM archetypes ORDER BY id").fetchall()
            return [
                AppearanceArchetype(
                    id=r["id"],
                    name=r["name"],
                    category=r["category"],
                    description=r["description"],
                    default_values=json.loads(r["default_values_json"]),
                    allowed_ranges=json.loads(r["allowed_ranges_json"]),
                    weighted_preferences=json.loads(r["weighted_preferences_json"]),
                    compatibility_hints=json.loads(r["compatibility_hints_json"]),
                )
                for r in rows
            ]

    def get_archetype(self, archetype_id: str) -> AppearanceArchetype | None:
        return next((a for a in self.list_archetypes() if a.id == archetype_id), None)

    def get_current_draft(self, host_id: str) -> VirtualHostAppearance | None:
        return self._get_flagged(host_id, "is_current_draft")

    def get_current_published(self, host_id: str) -> VirtualHostAppearance | None:
        return self._get_flagged(host_id, "is_current_published")

    def get_latest_appearance(self, host_id: str) -> VirtualHostAppearance | None:
        return self.get_current_draft(host_id) or self.get_current_published(host_id)

    def list_published_versions(self, host_id: str) -> list[VirtualHostAppearance]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM appearance_versions WHERE host_id=? AND status=? ORDER BY version DESC", (host_id, AppearanceStatus.published.value)).fetchall()
            return [self._row_to_appearance(r) for r in rows]

    def get_published_version_by_id(self, host_id: str, version_id: int) -> VirtualHostAppearance | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM appearance_versions WHERE host_id=? AND status=? AND id=?",
                (host_id, AppearanceStatus.published.value, version_id),
            ).fetchone()
            return self._row_to_appearance(row) if row else None

    def save_draft(self, host_id: str, profile: VirtualHostAppearance) -> VirtualHostAppearance:
        with self._conn() as conn:
            conn.execute("UPDATE appearance_versions SET is_current_draft=0 WHERE host_id=?", (host_id,))
            cur = conn.execute(
                """
                INSERT INTO appearance_versions(host_id,version,status,is_current_draft,is_current_published,identity_json,appearance_json,rendering_json,constraints_json,published_at,last_validated_at,created_at,derived_from_archetype)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    host_id,
                    profile.version,
                    AppearanceStatus.draft.value,
                    1,
                    0,
                    json.dumps(profile.identity.model_dump(mode="json")),
                    json.dumps(profile.appearance.model_dump(mode="json")),
                    json.dumps(profile.rendering.model_dump(mode="json")),
                    json.dumps(profile.constraints.model_dump(mode="json")),
                    profile.published_at.isoformat() if profile.published_at else None,
                    profile.last_validated_at.isoformat() if profile.last_validated_at else None,
                    datetime.now(UTC).isoformat(),
                    profile.derived_from_archetype,
                ),
            )
            profile.version_id = cur.lastrowid
        profile.status = AppearanceStatus.draft
        return profile

    def publish_draft(self, host_id: str, profile: VirtualHostAppearance) -> VirtualHostAppearance:
        with self._conn() as conn:
            conn.execute("UPDATE appearance_versions SET is_current_published=0 WHERE host_id=?", (host_id,))
            conn.execute("UPDATE appearance_versions SET is_current_draft=0 WHERE host_id=?", (host_id,))
            cur = conn.execute(
                """
                INSERT INTO appearance_versions(host_id,version,status,is_current_draft,is_current_published,identity_json,appearance_json,rendering_json,constraints_json,published_at,last_validated_at,created_at,derived_from_archetype)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    host_id,
                    profile.version,
                    AppearanceStatus.published.value,
                    0,
                    1,
                    json.dumps(profile.identity.model_dump(mode="json")),
                    json.dumps(profile.appearance.model_dump(mode="json")),
                    json.dumps(profile.rendering.model_dump(mode="json")),
                    json.dumps(profile.constraints.model_dump(mode="json")),
                    profile.published_at.isoformat() if profile.published_at else None,
                    profile.last_validated_at.isoformat() if profile.last_validated_at else None,
                    datetime.now(UTC).isoformat(),
                    profile.derived_from_archetype,
                ),
            )
            profile.version_id = cur.lastrowid
        return profile

    def clone_published_to_draft(self, host_id: str) -> VirtualHostAppearance:
        published = self.get_current_published(host_id)
        if not published:
            raise ValueError("published appearance not found")
        cloned = published.model_copy(deep=True)
        cloned.status = AppearanceStatus.draft
        cloned.last_validated_at = datetime.now(UTC)
        return self.save_draft(host_id, cloned)

    def clone_historical_published_to_draft(self, host_id: str, version_id: int) -> VirtualHostAppearance:
        source = self.get_published_version_by_id(host_id, version_id)
        if not source:
            raise ValueError("published version not found")
        cloned = source.model_copy(deep=True)
        cloned.status = AppearanceStatus.draft
        cloned.last_validated_at = datetime.now(UTC)
        return self.save_draft(host_id, cloned)

    def get_draft_and_published(self, host_id: str) -> dict[str, VirtualHostAppearance | None]:
        return {"draft": self.get_current_draft(host_id), "published": self.get_current_published(host_id)}

    def append_history(self, entry: AppearanceHistoryEntry) -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO appearance_history(timestamp,host_id,changed_by,action,previous_snapshot_json,new_snapshot_json) VALUES(?,?,?,?,?,?)",
                (
                    entry.timestamp.isoformat(),
                    entry.host_id,
                    entry.changed_by,
                    entry.action,
                    json.dumps(entry.previous_snapshot.model_dump(mode="json")) if entry.previous_snapshot else None,
                    json.dumps(entry.new_snapshot.model_dump(mode="json")),
                ),
            )

    def get_history(self, host_id: str) -> list[AppearanceHistoryEntry]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM appearance_history WHERE host_id=? ORDER BY id", (host_id,)).fetchall()
            result: list[AppearanceHistoryEntry] = []
            for r in rows:
                prev = VirtualHostAppearance.model_validate(json.loads(r["previous_snapshot_json"])) if r["previous_snapshot_json"] else None
                new = VirtualHostAppearance.model_validate(json.loads(r["new_snapshot_json"]))
                result.append(
                    AppearanceHistoryEntry(
                        timestamp=datetime.fromisoformat(r["timestamp"]),
                        host_id=r["host_id"],
                        changed_by=r["changed_by"],
                        action=r["action"],
                        previous_snapshot=prev,
                        new_snapshot=new,
                    )
                )
            return result

    def _get_flagged(self, host_id: str, col: str) -> VirtualHostAppearance | None:
        with self._conn() as conn:
            row = conn.execute(f"SELECT * FROM appearance_versions WHERE host_id=? AND {col}=1 ORDER BY id DESC LIMIT 1", (host_id,)).fetchone()
            return self._row_to_appearance(row) if row else None

    @staticmethod
    def _row_to_host(row: sqlite3.Row) -> VirtualHost:
        return VirtualHost(
            id=row["id"],
            name=row["name"],
            voice_id=row["voice_id"],
            persona=json.loads(row["persona_json"]),
            behavior=json.loads(row["behavior_json"]),
            schedule=row["schedule"],
            status=HostStatus(row["status"]),
            appearance_profile=None,
        )

    @staticmethod
    def _row_to_appearance(row: sqlite3.Row) -> VirtualHostAppearance:
        return VirtualHostAppearance(
            identity=json.loads(row["identity_json"]),
            appearance=json.loads(row["appearance_json"]),
            rendering=json.loads(row["rendering_json"]),
            constraints=json.loads(row["constraints_json"]),
            status=row["status"],
            version=row["version"],
            version_id=row["id"],
            derived_from_archetype=row["derived_from_archetype"] if "derived_from_archetype" in row.keys() else None,
            published_at=datetime.fromisoformat(row["published_at"]) if row["published_at"] else None,
            last_validated_at=datetime.fromisoformat(row["last_validated_at"]) if row["last_validated_at"] else None,
        )
