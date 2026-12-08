# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Copyright (c) 2025-2026 Dinakaran Ganesan

"""Tests for channel-level multi-DBC decoded signal separation and labeling."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import can

from core.bus_types import BusType
from core.channel_config import ChannelConfig
from core.dbc_decoder import DBCDecoder, MultiDBCDecoder, short_dbc_labels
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
    # DBC A: disjoint 0x100, differing overlapping 0x200 (scale=1), identical overlapping 0x400
    db_a = _write_custom_dbc(
        tmp_path / "alpha.dbc",
        [
            (0x100, "MsgA_Only", "SigA", 1, {1: "A_ON"}),
            (0x200, "Shared_Msg", "SharedSig", 1, {5: "FROM_A"}),
            (0x400, "Same_Msg", "SameSig", 1, {2: "SAME"}),
        ],
    )
    # DBC B: disjoint 0x300, differing overlapping 0x200 (scale=10), identical overlapping 0x400
    db_b = _write_custom_dbc(
        tmp_path / "beta.dbc",
        [
            (0x300, "MsgB_Only", "SigB", 2, None),
            (0x200, "Shared_Msg", "SharedSig", 10, {5: "FROM_B"}),
            (0x400, "Same_Msg", "SameSig", 1, {2: "SAME"}),
        ],
    )
    return db_a, db_b


def test_short_dbc_labels_distinguishes_names_concisely():
    kp31 = [
        "KP31项目 FRZCU 柴油 BD CAN Message list V2.0.6-20260930.dbc",
        "KP31项目 FRZCU 柴油 EP CAN Message list V2.0.6-20260930.dbc",
        "KP31项目 FRZCU 柴油 GL CAN Message list V2.0.8-20260930.dbc",
        "KP31项目 FRZCU 柴油 RE CAN Message list V2.0.4-20260930.dbc",
    ]
    assert short_dbc_labels(kp31) == ["BD", "EP", "GL", "RE"]
    assert short_dbc_labels(["alpha.dbc", "beta.dbc"]) == ["alpha", "beta"]
    assert short_dbc_labels(["Powertrain V1.dbc", "Powertrain V2.dbc"]) == ["V1", "V2"]
    assert short_dbc_labels(["dir_a/matrix.dbc", "dir_b/matrix.dbc"]) == [
        "dir_a/matrix",
        "dir_b/matrix",
    ]


def test_multi_dbc_decoder_separates_differing_overlaps_and_dedups_identical(tmp_path):
    db_a, db_b = _make_pair(tmp_path)
    dec_a = DBCDecoder(db_a)
    dec_b = DBCDecoder(db_b)
    multi = MultiDBCDecoder([dec_a, dec_b])

    assert multi.decoder_for_id(0x100, False) is dec_a
    assert multi.decoder_for_id(0x300, False) is dec_b
    assert multi.decoder_for_id(0x200, False) is dec_a
    assert multi.decoder_for_id(0x7FF, False) is None
    assert multi.candidates_for(0x300, False)[0].name == "MsgB_Only"
    assert len(multi.resolve_entries(0x400, False)) == 1
    assert multi.resolve_entries(0x400, False)[0][2] == "Same_Msg"
    assert [name for _s, _m, name in multi.resolve_entries(0x200, False)] == [
        "Shared_Msg [alpha]",
        "Shared_Msg [beta]",
    ]

    f_a = RawFrame(0.1, 1, 0x100, False, False, 8, bytes([1, 0, 0, 0, 0, 0, 0, 0]), "Rx")
    f_b = RawFrame(0.2, 1, 0x300, False, False, 8, bytes([3, 0, 0, 0, 0, 0, 0, 0]), "Rx")
    f_shared = RawFrame(0.3, 1, 0x200, False, False, 8, bytes([5, 0, 0, 0, 0, 0, 0, 0]), "Rx")
    f_same = RawFrame(0.4, 1, 0x400, False, False, 8, bytes([2, 0, 0, 0, 0, 0, 0, 0]), "Rx")

    s_a = multi.decode_frame(f_a)
    s_b = multi.decode_frame(f_b)
    s_shared = multi.decode_frame(f_shared)
    s_same = multi.decode_frame(f_same)

    assert s_a[0].message_name == "MsgA_Only" and s_a[0].value == "A_ON"
    assert s_b[0].message_name == "MsgB_Only" and s_b[0].numeric_value == 6.0
    assert [(s.message_name, s.numeric_value, s.value) for s in s_shared] == [
        ("Shared_Msg [alpha]", 5.0, "FROM_A"),
        ("Shared_Msg [beta]", 50.0, "FROM_B"),
    ]
    assert [(s.message_name, s.numeric_value, s.value) for s in s_same] == [
        ("Same_Msg", 2.0, "SAME"),
    ]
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
        writer.on_message_received(
            can.Message(arbitration_id=0x400, is_extended_id=False, data=[2, 0, 0, 0, 0, 0, 0, 0], timestamp=1.3, channel=0)
        )


def _run_load(blf_path: Path, cfg: ChannelConfig):
    worker = LoadWorker(str(blf_path), cfg)
    stores, failures = [], []
    worker.finished.connect(stores.append)
    worker.failed.connect(failures.append)
    worker.run()
    assert not failures, failures
    return stores[0]


def test_load_worker_vectorized_splits_differing_overlaps_without_double_counting(tmp_path):
    db_a, db_b = _make_pair(tmp_path)
    blf_path = tmp_path / "merged.blf"
    _write_blf(blf_path)

    cfg_ab = ChannelConfig(name="A-first", channels={(BusType.CAN, 1): [str(db_a), str(db_b)]})
    store = _run_load(blf_path, cfg_ab)
    try:
        keys = set(store.all_keys())
        assert keys == {
            "CH1::MsgA_Only::SigA",
            "CH1::MsgB_Only::SigB",
            "CH1::Same_Msg::SameSig",
            "CH1::Shared_Msg [alpha]::SharedSig",
            "CH1::Shared_Msg [beta]::SharedSig",
        }
        assert store.get_series("CH1::MsgA_Only::SigA").values[0] == 1.0
        assert store.get_series("CH1::MsgB_Only::SigB").values[0] == 8.0
        assert store.get_series("CH1::Same_Msg::SameSig").values[0] == 2.0
        s_alpha = store.get_series("CH1::Shared_Msg [alpha]::SharedSig")
        s_beta = store.get_series("CH1::Shared_Msg [beta]::SharedSig")
        assert s_alpha.values[0] == 5.0 and s_alpha.raw_values[0] == "FROM_A"
        assert s_beta.values[0] == 50.0 and s_beta.raw_values[0] == "FROM_B"

        # 4 physical frames total; must never double-count 0x200
        assert store.total_frames == 4
        assert store.decoded_frames == 4
        assert store.unmatched_frames == 0

        rfs = store.raw_frame_store
        assert "MsgA_Only" in rfs.name_table
        assert "MsgB_Only" in rfs.name_table
        assert "Same_Msg" in rfs.name_table
        assert "Shared_Msg" in rfs.name_table
        assert cfg_ab._decoder_cache[str(db_a)].stats["decode_success"] == 3
        assert cfg_ab._decoder_cache[str(db_b)].stats["decode_success"] == 2
        assert "alpha.dbc" in store.diagnostics_text
        assert "beta.dbc" in store.diagnostics_text
    finally:
        if store.raw_frame_store is not None:
            store.raw_frame_store.close()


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


def test_same_name_extra_signals_keep_two_faithful_dbc_sets(tmp_path):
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
    by_pair = {(s.message_name, s.signal_name): s for s in samples}
    assert set(by_pair) == {
        ("FLZCU_1 [primary]", "SharedSig"),
        ("FLZCU_1 [primary]", "SigOnlyPrimary"),
        ("FLZCU_1 [secondary]", "SharedSig"),
        ("FLZCU_1 [secondary]", "SigOnlySecondary"),
    }
    assert by_pair[("FLZCU_1 [primary]", "SharedSig")].numeric_value == 5.0
    assert by_pair[("FLZCU_1 [primary]", "SharedSig")].value == "PRIMARY_VAL"
    assert by_pair[("FLZCU_1 [secondary]", "SharedSig")].numeric_value == 50.0
    assert by_pair[("FLZCU_1 [secondary]", "SharedSig")].value == "SECONDARY_VAL"
    assert by_pair[("FLZCU_1 [secondary]", "SigOnlySecondary")].value == "EXTRA_ON"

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
        name="SeparateSets",
        channels={(BusType.CAN, 1): [str(db_primary), str(db_secondary)]},
    )
    store = _run_load(blf_path, cfg)
    try:
        assert store.get_series("CH1::FLZCU_1 [primary]::SharedSig").values[0] == 5.0
        assert store.get_series("CH1::FLZCU_1 [primary]::SigOnlyPrimary").values[0] == 7.0
        sec_shared = store.get_series("CH1::FLZCU_1 [secondary]::SharedSig")
        sec_extra = store.get_series("CH1::FLZCU_1 [secondary]::SigOnlySecondary")
        assert sec_shared.values[0] == 50.0 and sec_shared.raw_values[0] == "SECONDARY_VAL"
        assert sec_extra.values[0] == 9.0 and sec_extra.raw_values[0] == "EXTRA_ON"
        assert store.decoded_frames == 1 and store.unmatched_frames == 0
    finally:
        if store.raw_frame_store is not None:
            store.raw_frame_store.close()


def test_different_name_overlapping_id_keeps_both_messages_labeled(tmp_path):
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
    assert [(s.message_name, s.signal_name, s.numeric_value) for s in samples] == [
        ("Msg_Alpha [msg_a]", "SigAlpha", 3.0),
        ("Msg_Beta [msg_b]", "SigBeta", 4.0),
    ]


def test_decode_fallback_in_place_works_with_bus_decoder_map(tmp_path):
    from core.raw_frame_store import RawFrameStore
    from core.signal_store import SignalStore

    db_a, db_b = _make_pair(tmp_path)
    cfg = ChannelConfig(name="Fallback", channels={(BusType.CAN, 1): [str(db_a), str(db_b)]})
    cfg.build_all_decoders()

    rfs = RawFrameStore()
    try:
        rfs.append(1.0, 1, 0x100, 8, "Rx", False, False, bytes([1, 0, 0, 0, 0, 0, 0, 0]), "", False)
        rfs.append(1.1, 1, 0x300, 8, "Rx", False, False, bytes([4, 0, 0, 0, 0, 0, 0, 0]), "", False)
        rfs.append(1.2, 1, 0x200, 8, "Rx", False, False, bytes([5, 0, 0, 0, 0, 0, 0, 0]), "", False)
        rfs.append(1.3, 1, 0x400, 8, "Rx", False, False, bytes([2, 0, 0, 0, 0, 0, 0, 0]), "", False)
        rfs.seal()

        store = SignalStore()
        worker = LoadWorker("unused.blf", cfg)
        worker._decode_fallback_in_place(rfs, store, cfg.bus_decoder_map())

        assert store.decoded_frames == 4
        assert store.unmatched_frames == 0
        assert store.get_series("CH1::Shared_Msg [alpha]::SharedSig").values[0] == 5.0
        assert store.get_series("CH1::Shared_Msg [beta]::SharedSig").values[0] == 50.0
        assert store.get_series("CH1::Same_Msg::SameSig").values[0] == 2.0
    finally:
        rfs.close()

