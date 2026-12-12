"""Safe URL launcher using Python standard library webbrowser.open() only."""

from __future__ import annotations

import webbrowser
from collections.abc import Callable, Sequence

from src.core.config import is_safe_https_url


def open_task_urls(
    urls: Sequence[str],
    opener: Callable[[str], bool] | None = None,
) -> list[str]:
    """Open only verified https:// URLs in the user's default browser.

    Returns the list of URLs that passed validation and were dispatched.
    """
    dispatch = opener if opener is not None else (lambda u: webbrowser.open(u, new=2))
    opened: list[str] = []
    for raw_url in urls:
        url = raw_url.strip()
        if not is_safe_https_url(url):
            raise ValueError(f"Blocked non-HTTPS URL: {raw_url}")
        dispatch(url)
        opened.append(url)
    return opened
