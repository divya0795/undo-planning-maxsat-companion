"""MaxRestore: recovery planning as weighted MaxSAT for files that AI agents change.

The planner reads a change journal of one agent session (before- and after-images of every file each
action touched), the current tree, and a declarative workspace specification (entry-level parsers and
typed invariants). It chooses which journaled actions to invert and, for every shared structured file,
which value each entry takes, so that every invariant holds and as little of other writers' later work
as possible is lost. The plan is validated on a shadow copy before it is committed.

Builds on the write-safety test set (wsafety, v0.1.0); see companion/README.md.
"""
__version__ = "0.1.0"
