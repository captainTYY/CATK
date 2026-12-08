# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Copyright (c) 2025-2026 Dinakaran Ganesan

"""
ChannelConfig — maps bus channels to database file paths (.dbc, .arxml, .ldf).

This is the persistent "vehicle / project configuration" layer, kept
separate from session config (signals, plot layout, measurement path).

Saved as a standalone JSON file (.osvanta_ch):

    {
        "type": "osvanta_channel_config",
        "version": 4,
        "name": "Truck ECU Setup",
        "channels": {
            "CAN:1": ["/path/to/Powertrain.dbc", "/path/to/Body.dbc"],
            "CAN:2": ["/path/to/Chassis.arxml"],
            "LIN:1": ["/path/to/Doors.ldf"],
            "CAN:0": ["/path/to/FallbackAllCan.dbc"]   <- 0 = "All CAN"
        }
    }

Version history: 1 = DBC-only paths; 2 = DBC or ARXML paths; 3 = keys gain a
bus prefix so CAN and LIN channels of the same number stop colliding; 4 = each
channel stores an ordered list of database paths for merged decoding (priority
follows list order).  A v1/v2 file has bare integer keys and predates LIN
support, so every one of its channels loads as CAN; v1/v2/v3 single-string
values are normalised to single-element lists on load.  Only version 4 is
written.

Files written before the Osvanta rename carry the ".canscope_ch" extension
and a "canscope_channel_config" type. Both are still accepted on load; only
the new names are ever written.

Channel number 0 is the per-bus "All Channels" fallback: ``(CAN, 0)`` and
``(LIN, 0)`` are independent, so a LIN database is never pushed into CAN
extraction.

Usage in LoadWorker:
    channel_config.decoder_for(BusType.CAN, channel)  -> DBCDecoder | MultiDBCDecoder | None
    channel_config.can_decoder_map()                  -> {int | None: decoder}
"""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from core.bus_types import (
    ALL_CHANNELS_NUMBER,
    BusChannel,
    BusType,
    all_channels_key,
    channel_label,
    decode_key,
    encode_key,
    is_all_channels,
    sort_key,
)

# ── Sentinel: channel number 0 = "All Channels" on a given bus ───────────
ALL_CHANNELS_KEY = ALL_CHANNELS_NUMBER


def normalize_channel_paths(
    value: str | Path | Sequence[str | Path] | None,
) -> list[str]:
    """
    Normalise a channel database assignment to an ordered, deduplicated list of paths.

    Accepts None, a single path (str | Path), or a list/tuple of paths.
    """
    if value is None:
        return []
    if isinstance(value, (str, Path)):
        text = str(value).strip()
        return [text] if text else []
    if isinstance(value, (list, tuple)):
        seen: set[str] = set()
        paths: list[str] = []
        for item in value:
            if item is None:
                continue
            if not isinstance(item, (str, Path)):
                raise TypeError(
                    f"Channel database entry must be str or Path, got {type(item).__name__}"
                )
            text = str(item).strip()
            if text and text not in seen:
                seen.add(text)
                paths.append(text)
        return paths
    raise TypeError(
        f"Channel database mapping must be str, Path, list, tuple, or None, got {type(value).__name__}"
    )


class ChannelConfig:
    """
    Maps bus channels to ordered lists of database file paths (.dbc, .arxml or .ldf).

    Attributes
    ----------
    name : str
        Human-readable label (e.g. "Truck ECU v2").
    channels : dict[BusChannel, list[str]]
        ``{(bus, channel_num): [database_absolute_path, ...]}``.  Channel number
        ``ALL_CHANNELS_NUMBER`` (0) is that bus's fallback for unassigned
        channels.
    """

    FILE_EXTENSION = ".osvanta_ch"
    # Pre-rename names. Read, never written.
    LEGACY_FILE_EXTENSION = ".canscope_ch"

    CONFIG_TYPE = "osvanta_channel_config"
    LEGACY_TYPE = "canscope_channel_config"

    #: Written by save(); load() accepts 1, 2, 3 and 4.
    CONFIG_VERSION = 4

    def __init__(
        self,
        name: str = "Unnamed Configuration",
        channels: Mapping[BusChannel, str | Path | Sequence[str | Path]] | None = None,
    ) -> None:
        self.name = name
        # (bus, channel) → ordered list of database path strings
        normalized: dict[BusChannel, list[str]] = {}
        for key, value in (channels or {}).items():
            paths = normalize_channel_paths(value)
            if paths:
                normalized[key] = paths
        self.channels: dict[BusChannel, list[str]] = normalized

    # ── Factory methods ───────────────────────────────────────────────────

    @classmethod
    def from_single_dbc(cls, dbc_path: str) -> "ChannelConfig":
        """Compatibility helper: single-DBC workflow → apply to all CAN channels."""
        return cls(
            name=Path(dbc_path).stem,
            channels={all_channels_key(BusType.CAN): [str(dbc_path)]},
        )

    @classmethod
    def from_dict(
        cls,
        data: Mapping,
        default_name: str = "Unnamed",
    ) -> "ChannelConfig":
        """Construct a ChannelConfig from a session/project ``channel_config`` dict."""
        raw_name = data.get("name")
        name = str(raw_name) if raw_name is not None else default_name
        return cls(
            name=name,
            channels=cls._decode_channels(data.get("channels", {})),
        )

    @classmethod
    def load(cls, path: str | Path) -> "ChannelConfig":
        """Load a channel config (.osvanta_ch, or a legacy .canscope_ch)."""
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("type") not in (cls.CONFIG_TYPE, cls.LEGACY_TYPE):
            raise ValueError(f"Not a channel config file: {path}")
        return cls(
            name=str(data.get("name", "Unnamed")),
            channels=cls._decode_channels(data.get("channels", {})),
        )

    @staticmethod
    def _decode_channels(raw: dict) -> dict[BusChannel, list[str]]:
        """
        Parse the ``channels`` mapping from any config version.

        v1/v2 keys are bare integers written before LIN support existed, so
        ``decode_key`` reads them as CAN.  v1/v2/v3 single-string values are
        normalised to single-element lists.  Keys or values that cannot be
        parsed are skipped rather than aborting the load — one bad entry must
        not cost the user the rest of a working configuration.
        """
        if not isinstance(raw, Mapping):
            return {}
        channels: dict[BusChannel, list[str]] = {}
        for key, value in raw.items():
            try:
                bus_key = decode_key(key)
                paths = normalize_channel_paths(value)
            except (ValueError, TypeError):
                continue
            if paths:
                channels[bus_key] = paths
        return channels

    def to_dict(self) -> dict:
        """Serialise to a plain JSON-friendly dictionary (v4 list values)."""
        return {
            "name": self.name,
            "channels": {
                encode_key(key): paths
                for key, value in self.channels.items()
                if (paths := normalize_channel_paths(value))
            },
        }

    def save(self, path: str | Path) -> None:
        """Save to a .osvanta_ch JSON file."""
        payload = self.to_dict()
        data = {
            "type": self.CONFIG_TYPE,
            "version": self.CONFIG_VERSION,
            "name": payload["name"],
            "channels": payload["channels"],
        }
        Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")

    # ── Mutation helpers ──────────────────────────────────────────────────

    def add_database(self, key: BusChannel, path: str | Path) -> None:
        """Append *path* to *key*'s ordered database list if not already present."""
        paths = normalize_channel_paths(self.channels.get(key))
        for item in normalize_channel_paths(path):
            if item not in paths:
                paths.append(item)
        if paths:
            self.channels[key] = paths

    # ── Query helpers ─────────────────────────────────────────────────────

    def dbc_paths_for(self, bus: BusType, channel: int | None) -> list[str]:
        """
        Return the ordered list of database paths assigned to *channel* on
        *bus*, or that bus's All-Channels fallback, or ``[]`` if unassigned.

        The fallback is deliberately per-bus: a LIN database configured as
        "All LIN" must never be handed to CAN extraction.
        """
        if channel is not None:
            key = (bus, int(channel))
            if key in self.channels:
                paths = normalize_channel_paths(self.channels[key])
                if paths:
                    return paths
        return normalize_channel_paths(self.channels.get(all_channels_key(bus)))

    def dbc_path_for(self, bus: BusType, channel: int | None) -> str | None:
        """
        Return the highest-priority database path assigned to *channel* on
        *bus*, or that bus's All-Channels fallback, or None.
        """
        paths = self.dbc_paths_for(bus, channel)
        return paths[0] if paths else None

    def decoder_for(self, bus: BusType, channel: int | None):
        """
        Return a warm DBCDecoder (or MultiDBCDecoder if multiple DBCs are
        assigned) for *channel* on *bus*, or None.

        Sub-decoders are created lazily and cached — the same database file
        shared across channels reuses one decoder instance (saves RAM + parse time).
        """
        paths = self.dbc_paths_for(bus, channel)
        if not paths:
            return None
        decoders = [self._decoder_for_path(path) for path in paths]
        return self._multi_decoder_for(decoders)

    def _decoder_for_path(self, path: str):
        if path not in self._decoder_cache:
            from core.dbc_decoder import DBCDecoder
            self._decoder_cache[path] = DBCDecoder(path)
        return self._decoder_cache[path]

    def _multi_decoder_for(self, decoders: list):
        if not decoders:
            return None
        if len(decoders) == 1:
            return decoders[0]
        cache_key = tuple(id(dec) for dec in decoders)
        cached = self._multi_decoder_cache.get(cache_key)
        if cached is None:
            from core.dbc_decoder import MultiDBCDecoder
            cached = MultiDBCDecoder(decoders)
            self._multi_decoder_cache[cache_key] = cached
        return cached

    def can_decoder_map(self) -> dict[int | None, object | None]:
        """
        Return the CAN-only, integer-keyed ``{channel: decoder}`` view.

        The raw-CAN decode loops (BLF, ASC, raw-CAN CSV) match decoders against
        ``RawFrame.channel``, which is a plain integer with no bus dimension —
        those formats carry CAN only.  Handing them the bus-tagged
        :attr:`channels` mapping directly would fill the lookup with tuple keys
        that no integer channel can ever match, and decoding would silently
        yield nothing instead of raising.  ``None`` maps to the All-CAN
        fallback decoder, matching the convention those loops already use.

        Call :meth:`build_all_decoders` first; entries whose database failed to
        parse come back as ``None``, exactly as the previous inline lookup did.
        """
        cache = self._decoder_cache
        decoder_map: dict[int | None, object | None] = {}
        for (bus, number), raw in self.channels.items():
            if bus != BusType.CAN:
                continue
            channel = None if number == ALL_CHANNELS_NUMBER else number
            decoders = [
                cache[p] for p in normalize_channel_paths(raw)
                if cache.get(p) is not None
            ]
            decoder_map[channel] = self._multi_decoder_for(decoders)
        return decoder_map

    def bus_decoder_map(self) -> dict[BusChannel, object | None]:
        """
        Return the bus-tagged ``{(bus, channel): decoder}`` view.

        The counterpart to :meth:`can_decoder_map`, for the one loop that does
        know which bus a frame came from: the bulk vectorised decode, which
        reads the bus out of the raw-frame flags.  ``(bus, 0)`` is that bus's
        All-Channels fallback, so CAN and LIN each get their own — a single
        global fallback would hand an LDF to CAN extraction.

        Call :meth:`build_all_decoders` first; entries whose database failed to
        parse come back as ``None``.
        """
        cache = self._decoder_cache
        decoder_map: dict[BusChannel, object | None] = {}
        for key, raw in self.channels.items():
            decoders = [
                cache[p] for p in normalize_channel_paths(raw)
                if cache.get(p) is not None
            ]
            decoder_map[key] = self._multi_decoder_for(decoders)
        return decoder_map

    def build_all_decoders(self) -> dict[str, object]:
        """
        Pre-build and warm all decoders. Called before decode loop starts
        so the first frame doesn't pay the database parse cost.
        Returns {database_path: DBCDecoder}.
        """
        for path in self.all_dbc_paths():
            if path not in self._decoder_cache:
                from core.dbc_decoder import DBCDecoder
                self._decoder_cache[path] = DBCDecoder(path)
        return dict(self._decoder_cache)

    def is_empty(self) -> bool:
        return not any(normalize_channel_paths(v) for v in self.channels.values())

    def buses(self) -> list[BusType]:
        """Return the bus types this config assigns a database to."""
        seen: dict[BusType, None] = {}
        for bus, _number in self.channels:
            seen.setdefault(bus, None)
        return list(seen)

    def has_bus(self, bus: BusType) -> bool:
        """Return whether any channel on *bus* has a database assigned."""
        return any(key_bus == bus for key_bus, _number in self.channels)

    def all_dbc_paths(self, bus: BusType | None = None) -> list[str]:
        """Return deduplicated database paths, optionally for one bus only."""
        return list(dict.fromkeys(
            path
            for key, raw in self.channels.items()
            if bus is None or key[0] == bus
            for path in normalize_channel_paths(raw)
        ))

    def databases_for_bus(self, bus: BusType) -> list[tuple[str, int]]:
        """
        Return ``(path, bus_channel)`` pairs for *bus*, shaped for asammdf's
        ``extract_bus_logging(database_files=...)`` argument.  Channel 0 there
        means "any channel on this bus", which matches this module's
        All-Channels fallback exactly.
        """
        return [
            (path, int(number))
            for (key_bus, number), raw in self.channels.items()
            if key_bus == bus
            for path in normalize_channel_paths(raw)
        ]

    def assigned_channels(self, bus: BusType | None = None) -> list[BusChannel]:
        """Return channel keys with a specific assignment (excluding fallbacks)."""
        return [
            key for key in self.channels
            if not is_all_channels(key) and (bus is None or key[0] == bus)
        ]

    def summary(self) -> str:
        """Human-readable summary for the Log tab."""
        lines = [f'Channel config: "{self.name}"']
        for key in sorted(self.channels, key=sort_key):
            paths = normalize_channel_paths(self.channels[key])
            if not paths:
                continue
            names = " + ".join(Path(p).name for p in paths)
            lines.append(f"  {channel_label(key)} → {names}")
        return "\n".join(lines)

    # ── Internal ──────────────────────────────────────────────────────────

    @property
    def _decoder_cache(self) -> dict:
        # Stored on instance to survive across multiple decode runs in the
        # same session without re-parsing the database file.
        try:
            return self.__decoder_cache
        except AttributeError:
            self.__decoder_cache: dict = {}
            return self.__decoder_cache

    @property
    def _multi_decoder_cache(self) -> dict:
        try:
            return self.__multi_decoder_cache
        except AttributeError:
            self.__multi_decoder_cache: dict = {}
            return self.__multi_decoder_cache

    def invalidate_cache(self) -> None:
        """Force decoder re-creation (e.g. after a database changes on disk)."""
        try:
            del self.__decoder_cache
        except AttributeError:
            pass
        try:
            del self.__multi_decoder_cache
        except AttributeError:
            pass
