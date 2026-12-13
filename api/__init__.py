"""The read API over a finished run.

Typed endpoints over exactly what a run left behind: the report, the
exception queue, the certificates with their amounts resolved, the audit
chain, the learned rules, and the Q&A. Nothing here reconciles anything
and nothing here can write a fact, so the API cannot change a number -
it can only show one and say where it came from.
"""

from .app import app, create_app

__all__ = ["app", "create_app"]
