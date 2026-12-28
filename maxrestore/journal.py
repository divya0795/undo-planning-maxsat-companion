"""A change journal that keeps after-images as well as before-images.

wsafety's Journal stores the content each file had before an action (its before-image) and only the
SHA-256 of what the action wrote. An entry-level merge needs to know what the agent wrote into each
entry of a shared file, so MaxRestore's journal also stores the written content. Blobs are
content-addressed, so an after-image that is the next action's before-image is stored once.
"""
from __future__ import annotations

import copy
from pathlib import Path
from typing import List, Optional

from wsafety import workspace as ws
from wsafety.journal import Journal
from wsafety.ops import Tree


class RichJournal(Journal):
    after_bytes = 0                                     # blob bytes first written as an after-image
    before_bytes = 0                                    # blob bytes a before-image-only journal would hold

    def record(self, tree: Tree, session: str, action: int, changes: List[dict]) -> None:
        # Count the before-images a plain wsafety Journal would store, whether or not the blob is
        # already here as an earlier action's after-image.
        seen = self.__dict__.setdefault("_before_digests", set())
        for c in changes:
            before = tree.state.get(c["path"])
            if before is not None and before[0] not in seen:
                seen.add(before[0])
                self.before_bytes += len(tree.read(c["path"]))
        super().record(tree, session, action, changes)
        for c in changes:
            if c["data"] is not None:
                blob = self.folder / "blobs" / ws.sha(c["data"])
                if not blob.exists():
                    blob.write_bytes(c["data"])
                    self.after_bytes += len(c["data"])

    def before_only_size(self) -> int:
        """What a before-image-only journal of the same actions would occupy: its blobs plus the log."""
        return self.before_bytes + (self.log.stat().st_size if self.log.exists() else 0)

    def blob(self, digest: str) -> Optional[bytes]:
        p = self.folder / "blobs" / digest
        return p.read_bytes() if p.exists() else None

    def session_entries(self, session: str) -> List[dict]:
        """The session's journal entries that are not undone, oldest first."""
        return [e for e in self.entries if e["session"] == session and not e["undone"]]


def scratch_copy(journal: Journal, log: Path) -> Journal:
    """A copy of a journal whose undo marks and log do not touch the original, so several recovery
    methods can each start from the same journal state."""
    j = copy.copy(journal)
    j.entries = copy.deepcopy(journal.entries)
    j.log = Path(log)
    if j.log.exists():
        j.log.unlink()
    return j
