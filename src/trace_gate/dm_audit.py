"""Private write-once local evidence for the document query service."""

import base64
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from .dm_query import Exchange, unpack, wire


class FileAudit:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.directory.stat().st_mode & 0o077:
            raise PermissionError("audit directory must be private")

    def path(self, rid):
        return self.directory / (str(UUID(rid)) + ".json")

    def __call__(self, rid, exchange, evidence):
        payload = {
            "receipt": base64.b64encode(exchange.receipt).decode(),
            "proof": exchange.proof,
            "evidence": evidence,
            "result": None
            if exchange.result is None
            else base64.b64encode(exchange.result).decode(),
        }
        with NamedTemporaryFile(dir=self.directory, delete=False) as temp:
            try:
                temp.write(wire(payload))
                temp.flush()
                os.fsync(temp.fileno())
                os.link(temp.name, self.path(rid))
                fd = os.open(self.directory, os.O_RDONLY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            finally:
                Path(temp.name).unlink(missing_ok=True)

    def __getitem__(self, rid):
        row = unpack(self.path(rid).read_bytes())
        result = (
            None
            if row["result"] is None
            else base64.b64decode(row["result"], validate=True)
        )
        return Exchange(
            base64.b64decode(row["receipt"], validate=True), row["proof"], result
        ), row["evidence"]
