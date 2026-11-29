"""The links of a pager, for the admin's lists and the page layout's ``pagination()`` macro."""

from __future__ import annotations

from itertools import pairwise
from typing import TYPE_CHECKING, Any, NamedTuple

if TYPE_CHECKING:
    from django.core.paginator import Paginator

__all__ = ["PageLink", "page_links"]


class PageLink(NamedTuple):
    """A page number of a pager, or None for an ellipsis where the run skips pages.

    ``wide`` and ``narrow`` tell whether the link shows on a wide and on a narrow screen.
    """

    page: int | None
    wide: bool
    narrow: bool


def page_links(paginator: Paginator[Any], number: int) -> list[PageLink]:
    """The links of a pager at page ``number``.

    A wide screen shows two pages on each side of the current one. A narrow screen shows the first,
    the current and the last page, so that the pager fits on a phone.
    """
    wide = list(paginator.get_elided_page_range(number, on_each_side=2, on_ends=1))
    narrow = list(paginator.get_elided_page_range(number, on_each_side=0, on_ends=1))
    wide_gaps = {page for before, page in pairwise(wide) if not isinstance(before, int)}
    narrow_gaps = {page for before, page in pairwise(narrow) if not isinstance(before, int)}
    links = []
    for page in wide:
        if not isinstance(page, int):
            continue
        if page in wide_gaps or page in narrow_gaps:
            links.append(PageLink(None, wide=page in wide_gaps, narrow=page in narrow_gaps))
        links.append(PageLink(page, wide=True, narrow=page in narrow))
    return links
