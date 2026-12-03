"""Extract Mubasher's embedded financial-statement object from a saved page.

Mubasher server-renders the whole statement into the page as a JavaScript
object literal::

    midata.financialStatement = {'currency':'Egyptian Pound(EGP)','periods':[...]};

which an AngularJS ``FinancialStatementController`` then binds to. It is a
*literal*, not JSON: strings are single-quoted, and ``null`` appears as a bare
identifier.

**Parsed with ``ast``, never ``eval``.** The input is a remote document; the
only nodes accepted are the literal ones plus the single name ``null``.
Anything else — a call, an attribute, a comprehension — raises. This keeps a
hostile page from executing anything.

Reads a file. Makes no network request; fetching is the caller's job.
"""

from __future__ import annotations

import ast
import re
from typing import Any

#: The assignment, up to its terminating semicolon. The semicolon may be
#: followed by a newline (as the served page has it) or run straight into
#: ``</script>`` (as a minified page would), so neither is required -- an
#: end-of-line anchor alone made the parser fail on any minified variant and
#: report it as an unrecognisable page rather than a changed schema.
_ASSIGNMENT = re.compile(
    r"midata\.financialStatement\s*=\s*(\{.*?\})\s*;\s*(?=$|</script)",
    re.S | re.M | re.I,
)


class NotFound(Exception):
    """The page carries no embedded statement object."""


class UnsafeLiteral(Exception):
    """The object contains something that is not a literal."""


def _convert(node: ast.AST) -> Any:
    """Literal nodes only, plus the bare identifier ``null``."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Dict):
        return {
            _convert(k): _convert(v)
            for k, v in zip(node.keys, node.values)
            if k is not None
        }
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_convert(e) for e in node.elts]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        operand = _convert(node.operand)
        if not isinstance(operand, (int, float)):
            raise UnsafeLiteral(f"signed non-number: {operand!r}")
        return -operand if isinstance(node.op, ast.USub) else operand
    if isinstance(node, ast.Name):
        # JavaScript literals Python does not share.
        if node.id == "null":
            return None
        if node.id == "true":
            return True
        if node.id == "false":
            return False
        raise UnsafeLiteral(f"unexpected identifier {node.id!r}")
    raise UnsafeLiteral(f"unexpected node {type(node).__name__}")


def parse_object(source: str) -> dict[str, Any]:
    """Parse one JS object literal into Python data."""
    tree = ast.parse(source, mode="eval")
    value = _convert(tree.body)
    if not isinstance(value, dict):
        raise UnsafeLiteral(f"expected an object, got {type(value).__name__}")
    return value


def extract(html: str) -> dict[str, Any]:
    """The embedded statement object from one saved Mubasher page."""
    found = _ASSIGNMENT.search(html)
    if not found:
        raise NotFound(
            "no 'midata.financialStatement = {...};' assignment in this page. "
            "Either the page is not a financial-statements page, or the "
            "delivery mechanism has changed and the discovery note is stale."
        )
    return parse_object(found.group(1))


def line_items(statement: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten to one row per (period, section, label, year).

    Values are returned **exactly as the page carried them** — no scaling, no
    sign change, no renaming. Normalisation is a later decision that needs
    evidence about units, and this function deliberately does not make it.
    """
    rows: list[dict[str, Any]] = []
    for period in statement.get("periods", []) or []:
        for section in period.get("sections", []) or []:
            for record in section.get("records", []) or []:
                for year, value in (record.get("values") or {}).items():
                    rows.append(
                        {
                            "period_label": period.get("label"),
                            "section": section.get("label"),
                            "label": record.get("label"),
                            "year": year,
                            "raw_value": value,
                            "currency": statement.get("currency"),
                            "year_start": statement.get("yearStart"),
                        }
                    )
    return rows
