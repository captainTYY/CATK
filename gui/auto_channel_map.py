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

from functools import lru_cache
from pathlib import Path

from core.bus_types import BusChannel, BusType, channel_label
from core.channel_config import ChannelConfig

#: Local database pool. Project databases live outside the repository
#: (AGENTS.md); this directory is the tool's own stable copy.
DEFAULT_DBC_DIR = Path(r"D:\Tools\Osvanta\databases")
KP31_GLOB = "KP31项目 FRZCU 柴油*.dbc"
E702_GLOB = "**/*E702*.dbc"
DEFAULT_GLOB = KP31_GLOB
DEFAULT_MIN_IDS = 3
AUTO_CONFIG_NAME = "Auto channel map"

SETTING_ENABLED = "auto_channel_map"
SETTING_DBC_DIR = "auto_channel_map_dbc_dir"
SETTING_GLOB = "auto_channel_map_glob"


def resolve_project_pool(
    project: dict | None,
    measurement_path: str | None,
    default_dir: Path | None = None,
) -> tuple[Path, str] | None:
    """Return ``(dbc_dir, glob_pattern)`` for the active project, or ``None``.

    Explicit ``project["auto_channel_map"]`` settings take precedence; otherwise
    ``KP31`` (diesel) and ``E702``/``HQ702`` resolve to their matching pools
    inside ``default_dir``, and unknown vehicles return ``None``.
    """
    base_dir = DEFAULT_DBC_DIR if default_dir is None else default_dir
    proj = project or {}
    acm = proj.get("auto_channel_map")
    if acm is False:
        return None
    if isinstance(acm, dict):
        if acm.get("enabled") is False:
            return None
        if acm.get("dbc_dir") or acm.get("glob"):
            return (
                Path(acm.get("dbc_dir") or base_dir),
                str(acm.get("glob") or "*.dbc"),
            )

    raw_name = str(proj.get("name") or "")
    proj_name = raw_name.upper()
    mpath = str(measurement_path or "")
    mpath_upper = mpath.upper()

    if "KP31" in proj_name or (not proj_name and "KP31" in mpath_upper):
        if "汽油" in mpath or "汽油" in raw_name:
            return None
        return base_dir, KP31_GLOB

    if any(tag in proj_name for tag in ("E702", "HQ702")) or (
        not proj_name and any(tag in mpath_upper for tag in ("E702", "HQ702"))
    ):
        return base_dir, E702_GLOB

    return None


def _short_dbc_label(path: Path) -> str:
    """Compact label for log lines: 'KP31项目 FRZCU 柴油 GL V2.0.8-20260930'."""
    return (path.stem.replace("CAN Message list", "")
                   .replace("  ", " ").strip())


@lru_cache(maxsize=32)
def _load_pool_entry(
    resolved_path: str,
    mtime_ns: int,
    file_size: int,
) -> tuple[frozenset[int], dict[int, tuple[str, frozenset[tuple]]]]:
    """Parse IDs and per-message signal signatures once per unchanged pool file."""
    del mtime_ns, file_size
    from core.readers.db_format import database_message_metadata
    lengths, signatures = database_message_metadata(resolved_path)
    return frozenset(lengths), signatures


def _pool_ids(
    dbc_dir: Path, glob_pattern: str
) -> list[tuple[Path, frozenset[int], dict[int, tuple[str, frozenset[tuple]]]]]:
    """Parse the pool once; unreadable files are skipped, not fatal."""
    pool: list[tuple[Path, frozenset[int], dict[int, tuple[str, frozenset[tuple]]]]] = []
    for path in sorted(dbc_dir.glob(glob_pattern)):
        try:
            resolved = path.resolve()
            if any(part.lower() == "_archive" for part in resolved.parts):
                continue
            stat = resolved.stat()
            ids, signatures = _load_pool_entry(
                str(resolved), stat.st_mtime_ns, stat.st_size
            )
            if ids:
                pool.append((resolved, ids, signatures))
        except Exception:
            continue
    return pool


def _contributes_new_content(
    matched: frozenset[int],
    signatures: dict[int, tuple[str, frozenset[tuple]]],
    covered_ids: set[int],
    covered_sigs: dict[int, dict[str, set[tuple]]],
) -> bool:
    if matched - covered_ids:
        return True
    for fid in matched:
        existing_by_name = covered_sigs.get(fid)
        candidate = signatures.get(fid)
        if existing_by_name is None or candidate is None:
            continue
        msg_name, sig_tuples = candidate
        existing_tuples = existing_by_name.get(msg_name)
        if existing_tuples is None or (sig_tuples - existing_tuples):
            return True
    return False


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
    that contribute neither new frame IDs nor differing/extra message
    definitions beyond higher-ranked selections are skipped.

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
        candidates: list[
            tuple[int, int, Path, frozenset[int], dict[int, tuple[str, frozenset[tuple]]]]
        ] = []
        for path, db_ids, signatures in pool:
            matched = frozenset(ids & db_ids)
            hits = len(matched)
            if hits >= min_ids:
                candidates.append((hits, len(db_ids), path, matched, signatures))
        if not candidates:
            continue
        # More matching IDs wins; ties prefer the larger database, then
        # sorted-path order — deterministic across runs.
        candidates.sort(key=lambda item: (-item[0], -item[1], str(item[2])))

        selected: list[tuple[int, int, Path]] = []
        covered_ids: set[int] = set()
        covered_sigs: dict[int, dict[str, set[tuple]]] = {}
        for hits, db_size, path, matched, signatures in candidates:
            if max_dbs_per_channel is not None and len(selected) >= max_dbs_per_channel:
                break
            if not _contributes_new_content(matched, signatures, covered_ids, covered_sigs):
                continue
            selected.append((hits, db_size, path))
            covered_ids.update(matched)
            for fid in matched:
                sig_entry = signatures.get(fid)
                if sig_entry is None:
                    continue
                msg_name, sig_tuples = sig_entry
                covered_sigs.setdefault(fid, {}).setdefault(msg_name, set()).update(
                    sig_tuples
                )
        if not selected:
            continue

        mapping[channel] = [str(path) for _hits, _size, path in selected]
        parts = "+".join(
            f"{_short_dbc_label(path)}({hits})" for hits, _size, path in selected
        )
        report.append(
            f"{channel_label(channel)} → {parts} ({len(covered_ids)}/{len(ids)} ids)"
        )

    if not mapping:
        return None
    config = ChannelConfig(name=AUTO_CONFIG_NAME, channels=mapping)
    return config, report
