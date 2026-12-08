# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Copyright (c) 2025-2026 Dinakaran Ganesan

"""Tests for channel-level multi-DBC merged decoding."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import can

from core.bus_types import BusType
from core.channel_config import ChannelConfig
from core.dbc_decoder import DBCDecoder, MultiDBCDecoder
from core.debug_inspector import inspect_databases
from core.models import RawFrame
from gui.load_worker import LoadWorker
from gui.measurement_info import channel_rows

_DBC_TEMPLATE = """\
VERSION ""

NS_ :

BS_:

BU_: ECU

{messages}
{choices}
"""


def _write_custom_dbc(
    path: Path,
    messages: list[tuple[int, str, str, float, dict[int, str] | None]],
) -> Path:
    msg_blocks = []
    choice_blocks = []
    for fid, msg_name, sig_name, scale, val_table in messages:
        msg_blocks.append(
            f"BO_ {fid} {msg_name}: 8 ECU\n"
            f' SG_ {sig_name} : 0|8@1+ ({scale},0) [0|255] "" ECU'
        )
        if val_table:
            entries = " ".join(f'{k} "{v}"' for k, v in val_table.items())
            choice_blocks.append(f"VAL_ {fid} {sig_name} {entries} ;")
    path.write_text(
        _DBC_TEMPLATE.format(
            messages="\n".join(msg_blocks),
            choices="\n".join(choice_blocks),
        ),
        encoding="cp1252",
    )
    return path


def _make_pair(tmp_path: Path) -> tuple[Path, Path]:
    # DBC A defines 0x100 (MsgA_Only) and overlapping 0x200 (Shared_From_A, scale=1)
    db_a = _write_custom_dbc(
        tmp_path / "alpha.dbc",
        [
            (0x100, "MsgA_Only", "SigA", 1, {1: "A_ON"}),
            (0x200, "Shared_Msg", "SharedSig", 1, {5: "FROM_A"}),
        ],
    )
    # DBC B defines 0x300 (MsgB_Only) and overlapping 0x200 (Shared_From_B, scale=10)
    db_b = _write_custom_dbc(
        tmp_path / "beta.dbc",
        [
            (0x300, "MsgB_Only", "SigB", 2, None),
            (0x200, "Shared_Msg", "SharedSig", 10, {5: "FROM_B"}),
        ],
    )
    return db_a, db_b


def test_multi_dbc_decoder_routes_disjoint_and_overlapping_ids_by_priority(tmp_path):
    db_a, db_b = _make_pair(tmp_path)
    dec_a = DBCDecoder(db_a)
    dec_b = DBCDecoder(db_b)
    multi = MultiDBCDecoder([dec_a, dec_b])

    assert multi.decoder_for_id(0x100, False) is dec_a
    assert multi.decoder_for_id(0x300, False) is dec_b
    assert multi.decoder_for_id(0x200, False) is dec_a
    assert multi.decoder_for_id(0x7FF, False) is None
    assert multi.candidates_for(0x300, False)[0].name == "MsgB_Only"
    assert multi._choices_cache[("Shared_Msg", "SharedSig")] == {5: "FROM_A"}

    f_a = RawFrame(0.1, 1, 0x100, False, False, 8, bytes([1, 0, 0, 0, 0, 0, 0, 0]), "Rx")
    f_b = RawFrame(0.2, 1, 0x300, False, False, 8, bytes([3, 0, 0, 0, 0, 0, 0, 0]), "Rx")
    f_shared = RawFrame(0.3, 1, 0x200, False, False, 8, bytes([5, 0, 0, 0, 0, 0, 0, 0]), "Rx")

    s_a = multi.decode_frame(f_a)
    s_b = multi.decode_frame(f_b)
    s_shared = multi.decode_frame(f_shared)
    assert s_a[0].message_name == "MsgA_Only" and s_a[0].value == "A_ON"
    assert s_b[0].message_name == "MsgB_Only" and s_b[0].numeric_value == 6.0
    assert s_shared[0].numeric_value == 5.0 and s_shared[0].value == "FROM_A"

    # Reversing priority flips overlapping ID winner to dec_b
    multi_rev = MultiDBCDecoder([dec_b, dec_a])
    assert multi_rev.decoder_for_id(0x200, False) is dec_b
    assert multi_rev._choices_cache[("Shared_Msg", "SharedSig")] == {5: "FROM_B"}
    s_shared_rev = multi_rev.decode_frame(f_shared)
    assert s_shared_rev[0].numeric_value == 50.0 and s_shared_rev[0].value == "FROM_B"
    assert "alpha.dbc" in multi.diagnostics_text() and "beta.dbc" in multi.diagnostics_text()


def _write_blf(path: Path) -> None:
    with can.BLFWriter(str(path)) as writer:
        # python-can BLFWriter stores 0-based channel -> BLF native channel = idx + 1 (CAN 1)
        writer.on_message_received(
            can.Message(arbitration_id=0x100, is_extended_id=False, data=[1, 0, 0, 0, 0, 0, 0, 0], timestamp=1.0, channel=0)
        )
        writer.on_message_received(
            can.Message(arbitration_id=0x300, is_extended_id=False, data=[4, 0, 0, 0, 0, 0, 0, 0], timestamp=1.1, channel=0)
        )
        writer.on_message_received(
            can.Message(arbitration_id=0x200, is_extended_id=False, data=[5, 0, 0, 0, 0, 0, 0, 0], timestamp=1.2, channel=0)
        )


def _run_load(blf_path: Path, cfg: ChannelConfig):
    worker = LoadWorker(str(blf_path), cfg)
    stores, failures = [], []
    worker.finished.connect(stores.append)
    worker.failed.connect(failures.append)
    worker.run()
    assert not failures, failures
    return stores[0]


def test_load_worker_vectorized_merges_multiple_dbcs_on_same_channel(tmp_path):
    db_a, db_b = _make_pair(tmp_path)
    blf_path = tmp_path / "merged.blf"
    _write_blf(blf_path)

    cfg_ab = ChannelConfig(name="A-first", channels={(BusType.CAN, 1): [str(db_a), str(db_b)]})
    store = _run_load(blf_path, cfg_ab)
    try:
        keys = set(store.all_keys())
        assert "CH1::MsgA_Only::SigA" in keys
        assert "CH1::MsgB_Only::SigB" in keys
        assert "CH1::Shared_Msg::SharedSig" in keys
        assert store.get_series("CH1::MsgA_Only::SigA").values[0] == 1.0
        assert store.get_series("CH1::MsgB_Only::SigB").values[0] == 8.0
        # Priority 1 = alpha (scale=1)
        assert store.get_series("CH1::Shared_Msg::SharedSig").values[0] == 5.0
        assert store.decoded_frames == 3
        assert store.unmatched_frames == 0

        rfs = store.raw_frame_store
        assert "MsgA_Only" in rfs.name_table
        assert "MsgB_Only" in rfs.name_table
        assert "Shared_Msg" in rfs.name_table
        assert cfg_ab._decoder_cache[str(db_a)].stats["decode_success"] == 2
        assert cfg_ab._decoder_cache[str(db_b)].stats["decode_success"] == 1
        assert "alpha.dbc" in store.diagnostics_text
        assert "beta.dbc" in store.diagnostics_text
    finally:
        if store.raw_frame_store is not None:
            store.raw_frame_store.close()

    # Flip priority -> beta wins 0x200 (scale=10)
    cfg_ba = ChannelConfig(name="B-first", channels={(BusType.CAN, 1): [str(db_b), str(db_a)]})
    store_rev = _run_load(blf_path, cfg_ba)
    try:
        assert store_rev.get_series("CH1::Shared_Msg::SharedSig").values[0] == 50.0
        assert cfg_ba._decoder_cache[str(db_b)].stats["decode_success"] == 2
        assert cfg_ba._decoder_cache[str(db_a)].stats["decode_success"] == 1
    finally:
        if store_rev.raw_frame_store is not None:
            store_rev.raw_frame_store.close()


def test_inspector_and_measurement_info_show_multi_dbc_channels(tmp_path):
    db_a, db_b = _make_pair(tmp_path)
    cfg = ChannelConfig(
        name="Multi",
        channels={(BusType.CAN, 1): [str(db_a), str(db_b)]},
    )
    report = inspect_databases(cfg.channels, {(BusType.CAN, 1): {0x100, 0x200, 0x300}})
    assert "DATABASE: alpha.dbc" in report
    assert "DATABASE: beta.dbc" in report
    assert "Assignment: CAN 1" in report

    fake_store = SimpleNamespace(
        channels={(BusType.CAN, 1)},
        channel_frame_counts={(BusType.CAN, 1): 12},
    )
    rows = channel_rows(fake_store, cfg)
    assert rows == [("CAN 1", "12", "alpha.dbc + beta.dbc")]


def test_same_name_overlapping_id_merges_extra_signals_in_decoder_and_load_worker(tmp_path):
    db_primary = tmp_path / "primary.dbc"
    db_secondary = tmp_path / "secondary.dbc"
    db_primary.write_text(
        'VERSION ""\n\nNS_ :\n\nBS_:\n\nBU_: ECU\n\n'
        'BO_ 848 FLZCU_1: 8 ECU\n'
        ' SG_ SharedSig : 0|8@1+ (1,0) [0|255] "" ECU\n'
        ' SG_ SigOnlyPrimary : 8|8@1+ (1,0) [0|255] "" ECU\n'
        'VAL_ 848 SharedSig 5 "PRIMARY_VAL" ;\n',
        encoding="cp1252",
    )
    db_secondary.write_text(
        'VERSION ""\n\nNS_ :\n\nBS_:\n\nBU_: ECU\n\n'
        'BO_ 848 FLZCU_1: 8 ECU\n'
        ' SG_ SharedSig : 0|8@1+ (10,0) [0|2550] "" ECU\n'
        ' SG_ SigOnlySecondary : 16|8@1+ (1,0) [0|255] "" ECU\n'
        'VAL_ 848 SharedSig 5 "SECONDARY_VAL" ;\n'
        'VAL_ 848 SigOnlySecondary 9 "EXTRA_ON" ;\n',
        encoding="cp1252",
    )

    multi = MultiDBCDecoder([DBCDecoder(db_primary), DBCDecoder(db_secondary)])
    frame = RawFrame(0.5, 1, 0x350, False, False, 8, bytes([5, 7, 9, 0, 0, 0, 0, 0]), "Rx")
    samples = multi.decode_frame(frame)
    by_name = {s.signal_name: s for s in samples}
    assert set(by_name) == {"SharedSig", "SigOnlyPrimary", "SigOnlySecondary"}
    assert by_name["SharedSig"].numeric_value == 5.0
    assert by_name["SharedSig"].value == "PRIMARY_VAL"
    assert by_name["SigOnlyPrimary"].numeric_value == 7.0
    assert by_name["SigOnlySecondary"].numeric_value == 9.0
    assert by_name["SigOnlySecondary"].value == "EXTRA_ON"

    blf_path = tmp_path / "flzcu.blf"
    with can.BLFWriter(str(blf_path)) as writer:
        writer.on_message_received(
            can.Message(
                arbitration_id=0x350,
                is_extended_id=False,
                data=[5, 7, 9, 0, 0, 0, 0, 0],
                timestamp=1.0,
                channel=0,
            )
        )

    cfg = ChannelConfig(
        name="MergedSignals",
        channels={(BusType.CAN, 1): [str(db_primary), str(db_secondary)]},
    )
    store = _run_load(blf_path, cfg)
    try:
        assert store.get_series("CH1::FLZCU_1::SharedSig").values[0] == 5.0
        assert store.get_series("CH1::FLZCU_1::SigOnlyPrimary").values[0] == 7.0
        sec_series = store.get_series("CH1::FLZCU_1::SigOnlySecondary")
        assert sec_series.values[0] == 9.0
        assert sec_series.raw_values[0] == "EXTRA_ON"
    finally:
        if store.raw_frame_store is not None:
            store.raw_frame_store.close()


def test_different_name_overlapping_id_does_not_merge_signals(tmp_path):
    db_a = tmp_path / "msg_a.dbc"
    db_b = tmp_path / "msg_b.dbc"
    db_a.write_text(
        'VERSION ""\n\nNS_ :\n\nBS_:\n\nBU_: ECU\n\n'
        'BO_ 512 Msg_Alpha: 8 ECU\n'
        ' SG_ SigAlpha : 0|8@1+ (1,0) [0|255] "" ECU\n',
        encoding="cp1252",
    )
    db_b.write_text(
        'VERSION ""\n\nNS_ :\n\nBS_:\n\nBU_: ECU\n\n'
        'BO_ 512 Msg_Beta: 8 ECU\n'
        ' SG_ SigBeta : 8|8@1+ (1,0) [0|255] "" ECU\n',
        encoding="cp1252",
    )

    multi = MultiDBCDecoder([DBCDecoder(db_a), DBCDecoder(db_b)])
    frame = RawFrame(0.5, 1, 0x200, False, False, 8, bytes([3, 4, 0, 0, 0, 0, 0, 0]), "Rx")
    samples = multi.decode_frame(frame)
    assert [s.signal_name for s in samples] == ["SigAlpha"]
    assert samples[0].message_name == "Msg_Alpha"
