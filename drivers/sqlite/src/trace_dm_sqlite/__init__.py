"""Transactional, disposable projections. Only the owner writes or rebuilds a store."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path


class ProjectionStore:
    def __init__(self, path):
        self.path = Path(path).resolve()

    @property
    def identity(self):
        # Two paths to the same file are one logical store, including hard links.
        stat = self.path.stat()
        return stat.st_dev, stat.st_ino

    def rebuild(self, group, projections):
        """Replace one or both named projections in a single transaction."""
        rows = [
            (group, kind, revision, json.dumps(records, allow_nan=False))
            for kind, (revision, records) in projections.items()
        ]
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS projections "
                "(scope TEXT, kind TEXT, revision TEXT NOT NULL, records TEXT NOT NULL, "
                "PRIMARY KEY (scope, kind))"
            )
            db.executemany(
                "INSERT INTO projections VALUES (?, ?, ?, ?) "
                "ON CONFLICT(scope, kind) DO UPDATE SET "
                "revision=excluded.revision, records=excluded.records",
                rows,
            )

    def read(self, group, kind):
        try:
            with closing(
                sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)
            ) as db:
                row = db.execute(
                    "SELECT revision, records FROM projections WHERE scope=? AND kind=?",
                    (group, kind),
                ).fetchone()
        except sqlite3.OperationalError as exc:
            raise ConnectionError("projection service unavailable") from exc
        if row is None:
            raise ConnectionError("projection has not been built")
        return row[0], json.loads(row[1])
