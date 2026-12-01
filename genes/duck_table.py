"""django-tables2 data backed by a DuckDB query.

django-tables2 normally gets a Django QuerySet (or a Python list it sorts and
slices in memory). ``DuckTableData`` gives it a SQL query instead, so the work
stays in DuckDB:

- ``len(data)``      -> ``SELECT count(*)`` over the filtered rows (run once)
- ``data[a:b]``      -> the page's rows, via ``ORDER BY ... LIMIT ? OFFSET ?``
                        (keys first for sorted or deep pages; see ``key``)
- ``order_by(...)``  -> the table's sort, mapped through a whitelist of SQL
                        expressions, so a URL can never put SQL in the query

Pass an instance straight to a Table: ``MyTable(DuckTableData(...))``.
``django_tables2.data.TableData.from_data`` uses TableData subclasses as is.
"""
from __future__ import annotations

from typing import Any, Callable, Iterator, Sequence

from django_tables2.data import TableData
from django_tables2.utils import OrderBy

from . import duck


class DuckTableData(TableData):
    """Rows of a DuckDB query, counted, sorted and sliced in SQL.

    Arguments:
        from_sql: everything after SELECT's column list: ``FROM ... [JOIN ...]
            [WHERE ...]``, with ``?`` placeholders for ``params``.
        columns: the SELECT column list, e.g. ``"r.rep_id, r.rep"``.
        params: values for the placeholders in ``from_sql``.
        orderable: sort alias (a table column name) -> SQL expression.
            Only these can be sorted on.
        default_order: ORDER BY used when the table isn't sorted.
        tiebreak: appended to every ORDER BY so pages are stable.
        enrich: optional ``f(rows) -> rows`` run on each fetched page, for
            per-page lookups (e.g. lineage names for the visible rows).
        empty: if True, the result is known to be empty and no query runs.
        count: the number of rows, if already known (skips the COUNT query).
        key, key_from: optional two-step page fetch. ``key`` is a unique
            column (e.g. ``"r.rep_id"``) and ``key_from`` the unfiltered FROM
            with the same aliases (e.g. ``"FROM reps r"``). A page then first
            finds its keys reading only the filter and sort columns, and
            reads the full rows for just those keys. Without this, a sorted
            page over a scattered result reads every column of every match.
            In the default order (which should follow the key) the first
            pages use the plain query, which can stop early and is faster;
            pages past ``DEEP_ROWS`` use the two-step fetch too (see there).
    """

    #: In the default order, pages ending past this many rows fetch keys first.
    #: DuckDB runs ``ORDER BY ... LIMIT n OFFSET m`` as a top-N heap that stops
    #: early only while n + m is below ~0.7% of the input rows; past that it
    #: sorts every column of every row (63M reps: from page 17,692 on, which
    #: timed out). Sorting just the narrow key columns stays fast (~0.2-0.4 s
    #: for 63M rows at any depth).
    DEEP_ROWS = 10_000

    def __init__(self, from_sql: str, columns: str, params: Sequence[Any] = (),
                 orderable: dict[str, str] | None = None,
                 default_order: str = "", tiebreak: str = "",
                 enrich: Callable[[list[dict]], list[dict]] | None = None,
                 empty: bool = False, key: str = "", key_from: str = "",
                 count: int | None = None):
        super().__init__(data=None)
        self.from_sql = from_sql
        self.columns = columns
        self.params = list(params)
        self.orderable = orderable or {}
        self.default_order = default_order
        self.tiebreak = tiebreak
        self.enrich = enrich
        self.empty = empty
        self.key = key
        self.key_from = key_from
        self._order_sql = ""
        self._count: int | None = count

    # --- what django-tables2 calls ------------------------------------------
    def __len__(self) -> int:
        if self._count is None:
            self._count = 0 if self.empty else int(
                duck.scalar(f"SELECT count(*) {self.from_sql}", self.params))
        return self._count

    def __getitem__(self, key):
        if isinstance(key, slice):
            start, stop, step = key.indices(len(self))
            if step != 1:
                raise ValueError("DuckTableData only supports contiguous slices")
            return self.fetch(offset=start, limit=max(stop - start, 0))
        if key < 0:
            key += len(self)
        rows = self.fetch(offset=key, limit=1)
        if not rows:
            raise IndexError(key)
        return rows[0]

    def __iter__(self) -> Iterator[dict]:
        # Iterating the whole result is only for small tables; pages slice.
        return iter(self.fetch(offset=0, limit=len(self)))

    def order_by(self, aliases) -> None:
        """Sort by table column aliases ('-name' = descending), via the whitelist."""
        terms = []
        for alias in aliases:
            order = OrderBy(alias)
            expr = self.orderable.get(order.bare)
            if expr is None:
                continue
            terms.append(f"{expr} {'DESC' if order.is_descending else 'ASC'} NULLS LAST")
        self._order_sql = ", ".join(terms)

    @property
    def ordering(self):
        return None

    @property
    def verbose_name(self):
        return "row"

    @property
    def verbose_name_plural(self):
        return "rows"

    # --- SQL --------------------------------------------------------------
    def order_clause(self) -> str:
        terms = [t for t in (self._order_sql or self.default_order, self.tiebreak) if t]
        return f"ORDER BY {', '.join(terms)}" if terms else ""

    def sql(self) -> str:
        """The full query (without LIMIT/OFFSET), e.g. for exports."""
        return f"SELECT {self.columns} {self.from_sql} {self.order_clause()}"

    def page_sql(self, deep: bool = False) -> str:
        """The query for one page (placeholders: params, then LIMIT and OFFSET).
        ``deep``: the page ends past DEEP_ROWS."""
        order = self.order_clause()
        if not self.key or not (self._order_sql or deep):
            return f"{self.sql()} LIMIT ? OFFSET ?"
        return (f"SELECT {self.columns} {self.key_from} WHERE {self.key} IN "
                f"(SELECT {self.key} {self.from_sql} {order} LIMIT ? OFFSET ?) {order}")

    def fetch(self, offset: int, limit: int) -> list[dict]:
        if self.empty or limit <= 0:
            return []
        deep = offset + limit > self.DEEP_ROWS
        rows = duck.query(self.page_sql(deep), self.params + [int(limit), int(offset)])
        return self.enrich(rows) if self.enrich else rows
