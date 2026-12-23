"""The saved boards, one per platform: each fetched, uploaded and read back on its own, so one platform's trouble
never touches another's. `web.create_app` holds a store per platform; nothing here knows about HTTP routes."""

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .cli import STALE_MINUTES, Board
from .progress import Progress, RunCancelled
from .runs import write_aside
from .sources.http import REUSE_SECONDS, FetchError
from .sources.platforms import Platform


def ago(minutes: float) -> str:
    """How long ago, in the page's words (web/src/format.ts `ago`): "just now", "45 min ago", "2 h ago", "3 d ago"."""
    m = max(0, int(minutes // 1))
    if m < 1:
        return "just now"
    if m < 60:
        return f"{m} min ago"
    hours = m // 60
    return f"{hours} h ago" if hours < 24 else f"{hours // 24} d ago"


def move_old_board(data_dir: Path) -> None:
    """Before there were platforms, PrizePicks' board was `board.json`: put it where its store looks, once."""
    for old, new in (("board.json", "prizepicks.json"), ("board.meta.json", "prizepicks.meta.json")):
        source, target = data_dir / old, data_dir / "boards" / new
        if source.is_file() and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            source.replace(target)  # keeps its modified time, which is when the board was saved


class BoardStore:
    """One platform's saved board. `fetch(progress)` returns a fresh one's raw bytes, unchecked, or raises FetchError;
    `progress` is the run's (None outside a run), there only so a run whose client has gone stops waiting."""

    def __init__(self, platform: Platform, data_dir: Path, fetch: Callable[[Progress | None], bytes],
                 now: Callable[[], datetime]):
        self.platform, self.fetch, self.now = platform, fetch, now
        self.path = data_dir / "boards" / f"{platform.id}.json"
        self.meta_path = self.path.with_name(f"{platform.id}.meta.json")
        self._cache: tuple[int, dict] | None = None  # (mtime_ns, payload), swapped whole
        self._cache_lock = threading.Lock()
        # Held by whatever writes the board (an upload, a fetch, a run's fetch) from start to finish, so two writers
        # can't interleave. Always taken before _cache_lock, never inside it.
        self._write_lock = threading.Lock()

    def payload(self) -> dict | None:
        """The saved board, parsed once per save (real boards run to tens of MB); None when there's none."""
        if not self.path.is_file():
            return None
        with self._cache_lock:
            mtime = self.path.stat().st_mtime_ns
            if self._cache is None or self._cache[0] != mtime:
                self._cache = (mtime, json.loads(self.path.read_text()))
            return self._cache[1]

    def info(self) -> dict | None:
        if not self.path.is_file() or not self.meta_path.is_file():
            return None
        with self._cache_lock:  # a save rewrites the meta and swaps the board under this lock
            meta = json.loads(self.meta_path.read_text())
            saved = datetime.fromtimestamp(self.path.stat().st_mtime, timezone.utc)
        # Boards saved before the source was recorded were all uploads.
        return {"saved_at": saved.isoformat(), "projections": meta["projections"],
                "source": meta.get("source", "uploaded")}

    def _save(self, raw: bytes, payload: dict, source: str, filename: str | None = None) -> None:
        """Make this the board. Call under _write_lock."""
        # Written aside, then swapped in with its meta: a reader never sees half a board or a mismatched meta.
        tmp = write_aside(self.path, raw)
        with self._cache_lock:
            self.meta_path.write_text(json.dumps({"projections": self.platform.adapter.count(payload),
                                                  "source": source, "filename": filename}))
            tmp.replace(self.path)
            self._cache = (self.path.stat().st_mtime_ns, payload)

    def _fetch_and_save(self, progress: Progress | None = None) -> dict:
        """A fresh board, saved. Call under _write_lock. Raises FetchError, or RunCancelled once the run's client has
        gone: the download in flight can't be stopped, but nothing after it holds the board for a run nobody is
        watching."""
        raw = self.fetch(progress)
        if progress is not None:
            progress.check()
        payload = self.platform.adapter.read_feed(raw)
        self._save(raw, payload, "fetched")
        return payload

    def _seconds_old(self, info: dict) -> float:
        return self.now().timestamp() - datetime.fromisoformat(info["saved_at"]).timestamp()

    def _recently_fetched(self) -> bool:
        """Whether the saved board was fetched (not uploaded) less than REUSE_SECONDS ago: as good as a new fetch,
        and kinder to the feed. A board saved "in the future" (the clock moved back) isn't trusted."""
        info = self.info()
        return info is not None and info["source"] == "fetched" and 0 <= self._seconds_old(info) < REUSE_SECONDS

    def upload(self, raw: bytes, filename: str | None) -> dict:
        """Save a board from a file. Raises FetchError if it isn't one of this platform's."""
        payload = self.platform.adapter.read_feed(raw)
        with self._write_lock:
            self._save(raw, payload, "uploaded", filename)
        return self.info()

    def refresh(self) -> dict:
        """Fetch the board and save it; one fetched under a minute ago stays as it is. Raises FetchError."""
        with self._write_lock:
            if not self._recently_fetched():
                self._fetch_and_save()
        return self.info()

    def for_run(self, progress: Progress, fresh: bool = False, fallback: bool = True) -> Board:
        """The board a run prices: one fetched under a minute ago (unless `fresh`), else a new fetch, or when that
        fails (and `fallback`) the saved board with a warning saying so. With none of them, a failed Board saying why.
        Raises RunCancelled when the run's client has gone."""
        feed = self.platform.adapter.FEED
        with self._write_lock:
            progress.check()  # it may have waited its turn a while
            if not fresh and self._recently_fetched():
                return Board(self.payload(), self.info())
            try:
                return Board(self._fetch_and_save(progress), self.info())
            except FetchError as e:
                reason = f"couldn't fetch the board from {feed} ({e})"
            except RunCancelled:
                raise
            except Exception as e:  # noqa: BLE001 - a reader that breaks fails its own platform only (ADR 0004)
                reason = f"couldn't read the board from {feed} ({type(e).__name__}: {e})"
            info = self.info()
            if not fallback:
                return Board(failed=reason)
            if info is None:
                return Board(failed=f"{reason}, and there's no saved board to fall back on"
                             + (": upload one" if self.platform.adapter.APP_URL else ""))
            payload = self.payload()
        age = self._seconds_old(info) / 60
        warning = f"{reason}; this run used the saved board, {info['source']} {ago(age)}"
        if age > STALE_MINUTES:
            warning += f", so {self.platform.name} lines may have moved"
        return Board(payload, info, [warning])
