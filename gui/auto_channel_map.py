# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Copyright (c) 2025-2026 Dinakaran Ganesan

"""
Auto channel→database mapping: zero-configuration decoding for a known
database pool.

Different recorders number their physical buses differently (the same
segment shows up as ``CAN 2`` in one log and ``CAN 4`` in another), so a
channel configuration saved for one measurement mislabels the next. This
module ranks every database in a local pool against each channel's
pre-scanned frame-ID set and assigns the best match per channel, so a
freshly opened log decodes without touching the Database Manager.

The default pool is the four KP31 FRZCU diesel matrices kept as local
copies in ``databases/``; refresh them with the external
``kp31_auto_channel_map.py`` sync when a new matrix release arrives.
Channels matching fewer than ``min_ids`` database IDs are left unassigned
(private/diagnostic channels must not get a random database).

Used from ``main_window.open_measurement_path`` (after the pre-scan) and
from the decode path when no database is configured yet (``--config``
startup restore). Manual assignments made in the Database Manager stay in
effect until the next measurement is opened.
"""
from __future__ import annotations

from pathlib import Path

from core.bus_types import BusChannel, BusType, channel_label
from core.channel_config import ChannelConfig

#: Local database pool. Project databases live outside the repository
#: (AGENTS.md); this directory is the tool's own stable copy.
DEFAULT_DBC_DIR = Path(r"D:\Tools\Osvanta\databases")
DEFAULT_GLOB = "KP31项目 FRZCU 柴油*.dbc"
DEFAULT_MIN_IDS = 3

SETTING_ENABLED = "auto_channel_map"
SETTING_DBC_DIR = "auto_channel_map_dbc_dir"
SETTING_GLOB = "auto_channel_map_glob"


def _short_dbc_label(path: Path) -> str:
    """Compact label for log lines: 'KP31项目 FRZCU 柴油 GL V2.0.8-20260930'."""
    return (path.stem.replace("CAN Message list", "")
                   .replace("  ", " ").strip())


def _pool_ids(dbc_dir: Path, glob_pattern: str) -> list[tuple[Path, frozenset[int]]]:
    """Parse the pool once; unreadable files are skipped, not fatal."""
    from gui.dbc_manager import _load_database_match_data

    pool: list[tuple[Path, frozenset[int]]] = []
    for path in sorted(dbc_dir.glob(glob_pattern)):
        try:
            resolved = path.resolve()
            stat = resolved.stat()
            ids, _pgn_by_id, _lengths = _load_database_match_data(
                str(resolved), stat.st_mtime_ns, stat.st_size)
            if ids:
                pool.append((resolved, ids))
        except Exception:
            continue
    return pool


def auto_map_channel_config(
    channels: list[BusChannel],
    ids_per_channel: dict[BusChannel, set[int]],
    dbc_dir: Path | str = DEFAULT_DBC_DIR,
    glob_pattern: str = DEFAULT_GLOB,
    min_ids: int = DEFAULT_MIN_IDS,
    max_dbs_per_channel: int | None = None,
) -> tuple[ChannelConfig, list[str]] | None:
    """Assign each CAN channel all pool databases meeting *min_ids* in hit order.

    Databases are ranked by ``(-hits, -len(db_ids), str(path))`` and databases
    that contribute no new frame IDs beyond higher-ranked selections on the
    same channel are skipped.

    Returns ``(config, report_lines)`` — or ``None`` when nothing could be
    assigned (empty/missing pool, no channel reached ``min_ids``).
    """
    dbc_dir = Path(dbc_dir)
    if not dbc_dir.is_dir():
        return None
    pool = _pool_ids(dbc_dir, glob_pattern)
    if not pool:
        return None

    mapping: dict[BusChannel, list[str]] = {}
    report: list[str] = []
    for channel in channels:
        if channel[0] is not BusType.CAN:
            continue                      # the pool is CAN-only; never touch LIN
        ids = ids_per_channel.get(channel) or set()
        if not ids:
            continue
        candidates: list[tuple[int, int, Path, frozenset[int]]] = []
        for path, db_ids in pool:
            matched = frozenset(ids & db_ids)
            hits = len(matched)
            if hits >= min_ids:
                candidates.append((hits, len(db_ids), path, matched))
        if not candidates:
            continue
        # More matching IDs wins; ties prefer the larger database, then
        # sorted-path order — deterministic across runs.
        candidates.sort(key=lambda item: (-item[0], -item[1], str(item[2])))

        selected: list[tuple[int, int, Path]] = []
        covered: set[int] = set()
        for hits, db_size, path, matched in candidates:
            if max_dbs_per_channel is not None and len(selected) >= max_dbs_per_channel:
                break
            if not (matched - covered):
                continue
            selected.append((hits, db_size, path))
            covered.update(matched)
        if not selected:
            continue

        mapping[channel] = [str(path) for _hits, _size, path in selected]
        parts = "+".join(
            f"{_short_dbc_label(path)}({hits})" for hits, _size, path in selected
        )
        report.append(
            f"{channel_label(channel)} → {parts} ({len(covered)}/{len(ids)} ids)"
        )

    if not mapping:
        return None
    config = ChannelConfig(name="Auto channel map", channels=mapping)
    return config, report
