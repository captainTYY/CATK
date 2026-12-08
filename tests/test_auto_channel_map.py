# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Copyright (c) 2025-2026 Dinakaran Ganesan

"""Tests for gui/auto_channel_map.py — per-channel best-database assignment."""
from __future__ import annotations

from pathlib import Path

from core.bus_types import BusChannel, BusType
from gui.auto_channel_map import auto_map_channel_config

_DBC_TEMPLATE = """\
VERSION ""

NS_ :

BS_:

BU_: ECU

{messages}
"""


def _write_dbc(path: Path, frame_ids: list[int]) -> None:
    messages = "\n".join(
        f"BO_ {fid} Msg{fid:x}: 8 ECU\n"
        f" SG_ Sig{fid:x} : 0|8@1+ (1,0) [0|255] \"\" ECU\n"
        for fid in frame_ids
    )
    path.write_text(_DBC_TEMPLATE.format(messages=messages), encoding="cp1252")


def _make_pool(tmp_path: Path) -> Path:
    """Alpha knows 0x100..0x103 (4 IDs), Beta knows 0x200..0x202 (3 IDs)."""
    pool = tmp_path / "pool"
    pool.mkdir()
    _write_dbc(pool / "DB Alpha.dbc", [0x100, 0x101, 0x102, 0x103])
    _write_dbc(pool / "DB Beta.dbc", [0x200, 0x201, 0x202])
    return pool


def test_best_database_per_channel(tmp_path):
    pool = _make_pool(tmp_path)
    channels = [(BusType.CAN, 1), (BusType.CAN, 2)]
    ids = {
        (BusType.CAN, 1): {0x100, 0x101, 0x102, 0x999},
        (BusType.CAN, 2): {0x200, 0x201, 0x202},
    }
    result = auto_map_channel_config(channels, ids, dbc_dir=pool, glob_pattern='*.dbc')
    assert result is not None
    config, report = result
    assert config.channels == {
        (BusType.CAN, 1): [str((pool / "DB Alpha.dbc").resolve())],
        (BusType.CAN, 2): [str((pool / "DB Beta.dbc").resolve())],
    }
    assert len(report) == 2
    assert "CAN 1" in report[0] and "DB Alpha(3)" in report[0] and "(3/4 ids)" in report[0]


def test_channel_below_min_ids_is_left_unassigned(tmp_path):
    pool = _make_pool(tmp_path)
    channels = [(BusType.CAN, 1)]
    ids = {(BusType.CAN, 1): {0x100, 0x999, 0x998}}   # only 1 pool hit
    result = auto_map_channel_config(channels, ids, dbc_dir=pool, glob_pattern='*.dbc')
    assert result is None                                # nothing mappable at all
    relaxed = auto_map_channel_config(channels, ids, dbc_dir=pool, glob_pattern='*.dbc', min_ids=1)
    assert relaxed is not None
    assert relaxed[0].channels == {(BusType.CAN, 1): [str((pool / "DB Alpha.dbc").resolve())]}


def test_missing_or_empty_pool_returns_none(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert auto_map_channel_config([(BusType.CAN, 1)], {(BusType.CAN, 1): {0x100}},
                                   dbc_dir=empty) is None
    assert auto_map_channel_config([(BusType.CAN, 1)], {(BusType.CAN, 1): {0x100}},
                                   dbc_dir=tmp_path / "no-such-dir") is None  # 池不存在


def test_tie_prefers_larger_database(tmp_path):
    pool = tmp_path / "pool"
    pool.mkdir()
    _write_dbc(pool / "DB Small.dbc", [0x100, 0x101])
    _write_dbc(pool / "DB Big.dbc", [0x100, 0x101, 0x102, 0x103])
    result = auto_map_channel_config(
        [(BusType.CAN, 5)], {(BusType.CAN, 5): {0x100, 0x101}},
        dbc_dir=pool, glob_pattern='*.dbc', min_ids=2)
    assert result is not None
    assert result[0].channels[(BusType.CAN, 5)][0] == str((pool / "DB Big.dbc").resolve())


def test_lin_channels_are_never_assigned(tmp_path):
    pool = _make_pool(tmp_path)
    result = auto_map_channel_config(
        [(BusType.LIN, 1)], {(BusType.LIN, 1): {0x100, 0x101, 0x102}},
        dbc_dir=pool, glob_pattern='*.dbc')
    assert result is None


def test_report_counts_use_channel_id_total(tmp_path):
    pool = _make_pool(tmp_path)
    result = auto_map_channel_config(
        [(BusType.CAN, 7)],
        {(BusType.CAN, 7): {0x200, 0x201, 0x202, 0x300, 0x301}},
        dbc_dir=pool, glob_pattern='*.dbc')
    assert result is not None
    assert "DB Beta(3) (3/5 ids)" in result[1][0]


def test_multi_dbc_channel_mounts_all_contributing_dbs_and_skips_shadowed(tmp_path):
    pool = tmp_path / "pool"
    pool.mkdir()
    alpha = (pool / "DB Alpha.dbc").resolve()
    beta = (pool / "DB Beta.dbc").resolve()
    gamma = (pool / "DB Shadowed.dbc").resolve()
    _write_dbc(alpha, [0x100, 0x101, 0x102, 0x103])   # 4 hits
    _write_dbc(beta, [0x200, 0x201, 0x202])           # 3 hits (disjoint)
    _write_dbc(gamma, [0x100, 0x101, 0x102])          # 3 hits, 100% shadowed by Alpha

    ids = {(BusType.CAN, 1): {0x100, 0x101, 0x102, 0x103, 0x200, 0x201, 0x202, 0x999}}
    result = auto_map_channel_config(
        [(BusType.CAN, 1)], ids, dbc_dir=pool, glob_pattern='*.dbc', min_ids=3
    )
    assert result is not None
    config, report = result
    assert config.channels[(BusType.CAN, 1)] == [str(alpha), str(beta)]
    assert str(gamma) not in config.channels[(BusType.CAN, 1)]
    assert report == ["CAN 1 → DB Alpha(4)+DB Beta(3) (7/8 ids)"]

    capped = auto_map_channel_config(
        [(BusType.CAN, 1)], ids, dbc_dir=pool, glob_pattern='*.dbc',
        min_ids=3, max_dbs_per_channel=1,
    )
    assert capped is not None
    assert capped[0].channels[(BusType.CAN, 1)] == [str(alpha)]


def test_auto_map_keeps_same_id_database_when_it_adds_extra_signals(tmp_path):
    pool = tmp_path / "pool"
    pool.mkdir()
    gl = (pool / "DB GL.dbc").resolve()
    re_db = (pool / "DB RE.dbc").resolve()
    gl.write_text(
        'VERSION ""\n\nNS_ :\n\nBS_:\n\nBU_: ECU\n\n'
        'BO_ 848 FLZCU_1: 8 ECU\n SG_ Sig1 : 0|8@1+ (1,0) [0|255] "" ECU\n'
        'BO_ 1180 ACU_1: 8 ECU\n SG_ SigA : 0|8@1+ (1,0) [0|255] "" ECU\n'
        'BO_ 256 ExtraGL: 8 ECU\n SG_ SigG : 0|8@1+ (1,0) [0|255] "" ECU\n',
        encoding="cp1252",
    )
    re_db.write_text(
        'VERSION ""\n\nNS_ :\n\nBS_:\n\nBU_: ECU\n\n'
        'BO_ 848 FLZCU_1: 8 ECU\n'
        ' SG_ Sig1 : 0|8@1+ (1,0) [0|255] "" ECU\n'
        ' SG_ SigExtraRE : 8|8@1+ (1,0) [0|255] "" ECU\n'
        'BO_ 1180 ACU_1: 8 ECU\n SG_ SigA : 0|8@1+ (1,0) [0|255] "" ECU\n',
        encoding="cp1252",
    )

    ids = {(BusType.CAN, 2): {0x350, 0x49C, 0x100}}
    result = auto_map_channel_config(
        [(BusType.CAN, 2)], ids, dbc_dir=pool, glob_pattern="*.dbc", min_ids=2
    )
    assert result is not None
    config, _report = result
    assert config.channels[(BusType.CAN, 2)] == [str(gl), str(re_db)]


def test_auto_map_keeps_same_id_database_when_signal_scale_differs(tmp_path):
    pool = tmp_path / "pool"
    pool.mkdir()
    gl = (pool / "DB GL.dbc").resolve()
    re_db = (pool / "DB RE.dbc").resolve()
    gl.write_text(
        'VERSION ""\n\nNS_ :\n\nBS_:\n\nBU_: ECU\n\n'
        'BO_ 848 FLZCU_1: 8 ECU\n SG_ Sig1 : 0|8@1+ (1,0) [0|255] "" ECU\n'
        'BO_ 1180 ACU_1: 8 ECU\n SG_ SigA : 0|8@1+ (1,0) [0|255] "" ECU\n'
        'BO_ 256 ExtraGL: 8 ECU\n SG_ SigG : 0|8@1+ (1,0) [0|255] "" ECU\n',
        encoding="cp1252",
    )
    re_db.write_text(
        'VERSION ""\n\nNS_ :\n\nBS_:\n\nBU_: ECU\n\n'
        'BO_ 848 FLZCU_1: 8 ECU\n SG_ Sig1 : 0|8@1+ (0.5,0) [0|127.5] "" ECU\n'
        'BO_ 1180 ACU_1: 8 ECU\n SG_ SigA : 0|8@1+ (1,0) [0|255] "" ECU\n',
        encoding="cp1252",
    )

    ids = {(BusType.CAN, 2): {0x350, 0x49C, 0x100}}
    result = auto_map_channel_config(
        [(BusType.CAN, 2)], ids, dbc_dir=pool, glob_pattern="*.dbc", min_ids=2
    )
    assert result is not None
    assert result[0].channels[(BusType.CAN, 2)] == [str(gl), str(re_db)]


def test_resolve_project_pool_by_project_and_path(tmp_path):
    from gui.auto_channel_map import (
        DEFAULT_DBC_DIR,
        E702_GLOB,
        KP31_GLOB,
        resolve_project_pool,
    )

    assert resolve_project_pool({"name": "KP31"}, None) == (DEFAULT_DBC_DIR, KP31_GLOB)
    assert resolve_project_pool({}, r"D:\KP31\Log\07_空调不响应\logger1.blf") == (
        DEFAULT_DBC_DIR,
        KP31_GLOB,
    )
    assert resolve_project_pool({}, r"D:\KP31\Log\汽油\test.blf") is None
    assert resolve_project_pool({"name": "KP31 汽油"}, None) is None

    assert resolve_project_pool({"name": "E702"}, None) == (DEFAULT_DBC_DIR, E702_GLOB)
    assert resolve_project_pool({"name": "HQ702"}, None) == (DEFAULT_DBC_DIR, E702_GLOB)
    assert resolve_project_pool({}, r"D:\P601\E702_HuanmoTest\foo.blf") == (
        DEFAULT_DBC_DIR,
        E702_GLOB,
    )

    assert resolve_project_pool({"name": "P717"}, r"D:\P717\log.blf") is None
    assert resolve_project_pool({}, r"D:\Logs\unknown.blf") is None

    custom_dir = tmp_path / "custom_db"
    assert resolve_project_pool(
        {"name": "P717", "auto_channel_map": {"dbc_dir": str(custom_dir), "glob": "P717*.dbc"}},
        None,
    ) == (custom_dir, "P717*.dbc")
    assert resolve_project_pool(
        {"name": "KP31", "auto_channel_map": {"enabled": False}},
        None,
    ) is None


def test_pool_ids_skips_archive_directory(tmp_path):
    from gui.auto_channel_map import E702_GLOB, _pool_ids

    pool = tmp_path / "db"
    (pool / "E702-26").mkdir(parents=True)
    (pool / "_archive" / "E702-old").mkdir(parents=True)
    active = (pool / "E702-26" / "FAW_E702_Active.dbc").resolve()
    archived = (pool / "_archive" / "E702-old" / "FAW_E702_Old.dbc").resolve()
    _write_dbc(active, [0x100, 0x101, 0x102])
    _write_dbc(archived, [0x200, 0x201, 0x202])

    entries = _pool_ids(pool, E702_GLOB)
    assert [path for path, _ids, _sigs in entries] == [active]


def test_main_window_coexistence_guard_protects_manual_pool_config(qapp, monkeypatch, tmp_path):
    from core.channel_config import ChannelConfig
    from gui.auto_channel_map import AUTO_CONFIG_NAME
    from gui.main_window import MainWindow

    pool = tmp_path / "databases"
    pool.mkdir()
    e702_dbc = (pool / "E702_TestLog_203sig.dbc").resolve()
    other_e702 = (pool / "E702_Other.dbc").resolve()
    _write_dbc(e702_dbc, [0x100, 0x101, 0x102])
    _write_dbc(other_e702, [0x200, 0x201, 0x202])

    monkeypatch.setenv("CATK_DATA_DIR", str(tmp_path / "appdata"))
    monkeypatch.setattr("gui.auto_channel_map.DEFAULT_DBC_DIR", pool)
    window = MainWindow("AutoMap guard test", "test")
    try:
        window.measurement_path = str(tmp_path / "E702_run.blf")
        window.project = {"name": "E702"}
        window._prescan_cache = (
            window.measurement_path,
            [(BusType.CAN, 1)],
            {(BusType.CAN, 1): {0x200, 0x201, 0x202}},
            {},
        )
        # Explicit config whose DBC lives inside databases/ must NOT be overwritten
        explicit = ChannelConfig(
            name="E702 telemetry 203 signals",
            channels={(BusType.CAN, 1): str(e702_dbc)},
        )
        window.channel_config = explicit
        assert window._apply_auto_channel_map() is False
        assert window.channel_config is explicit

        # Previous auto-generated config SHOULD re-map on a new measurement
        window.channel_config = ChannelConfig(
            name=AUTO_CONFIG_NAME,
            channels={(BusType.CAN, 1): str(e702_dbc)},
        )
        assert window._apply_auto_channel_map() is True
        assert window.channel_config.channels == {(BusType.CAN, 1): [str(other_e702)]}
    finally:
        window.close()

