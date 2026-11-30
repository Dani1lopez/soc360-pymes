"""Helpers to inspect SQLAlchemy statements captured from a mocked session."""

from __future__ import annotations

import operator

from sqlalchemy.sql import visitors
from sqlalchemy.sql.elements import BinaryExpression, BindParameter, ColumnElement


def where_equalities(stmt: object) -> dict[str, object]:
    """Return ``{column: value}`` for every ``column == <bound value>`` in ``stmt``.

    Rendering the statement with ``str()`` is not enough: a plain
    ``select(Model)`` lists every column name, including the predicate ones.
    """
    found: dict[str, object] = {}
    for node in visitors.iterate(stmt):  # type: ignore[arg-type]
        if (
            isinstance(node, BinaryExpression)
            and node.operator is operator.eq
            and isinstance(node.left, ColumnElement)
            and isinstance(node.right, BindParameter)
        ):
            found[str(getattr(node.left, "name", node.left))] = node.right.value
    return found
