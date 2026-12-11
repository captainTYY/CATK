# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Copyright (c) 2026 Tony Tian (CATK)

"""Unit tests for vectorized decoding, including Motorola big-endian signals."""
from __future__ import annotations

import cantools
import numpy as np
import pytest

from core.vectorized_decoder import MessageVectorDecoder

_KWARGS = {
    'decode_choices': False,
    'scaling': True,
    'allow_truncated': True,
    'allow_excess': True,
}

_BE_DBC = '''VERSION ""
NS_ :
BS_:
BU_: ECU

BO_ 300 BEStd: 8 ECU
 SG_ Flag : 7|1@0+ (1,0) [0|1] "" ECU
 SG_ CrossUnsigned : 6|11@0+ (0.5,-10) [-10|1013.5] "C" ECU
 SG_ CrossSigned : 20|13@0- (0.25,0) [-1024|1023.75] "" ECU
 SG_ ByteAligned16 : 39|16@0+ (1,0) [0|65535] "" ECU

BO_ 301 BEWideAligned: 8 ECU
 SG_ Wide64U : 7|64@0+ (1,0) [0|0] "" ECU

BO_ 302 BEWideSigned: 8 ECU
 SG_ Wide64S : 7|64@0- (1,0) [0|0] "" ECU

BO_ 303 BEWideUnaligned: 9 ECU
 SG_ Prefix : 7|4@0+ (1,0) [0|15] "" ECU
 SG_ Unaligned60 : 3|60@0+ (1,0) [0|0] "" ECU

BO_ 304 BECanFd: 64 ECU
 SG_ LowFd : 7|16@0+ (1,0) [0|65535] "" ECU
 SG_ HighFd : 487|16@0- (0.1,5) [-3271.8|3281.7] "" ECU

BO_ 305 BEMux: 8 ECU
 SG_ Mux M : 7|4@0+ (1,0) [0|15] "" ECU
 SG_ Common : 3|12@0+ (1,0) [0|4095] "" ECU
 SG_ Branch0 m0 : 23|16@0+ (0.1,0) [0|6553.5] "" ECU
 SG_ Branch1 m1 : 23|16@0- (1,0) [-32768|32767] "" ECU
'''


@pytest.fixture(scope='module')
def be_db():
    return cantools.database.load_string(_BE_DBC, database_format='dbc')


@pytest.mark.parametrize('msg_name', [
    'BEStd', 'BEWideAligned', 'BEWideSigned', 'BEWideUnaligned', 'BECanFd',
])
def test_motorola_big_endian_signals_are_fast_and_match_cantools(be_db, msg_name):
    message = be_db.get_message_by_name(msg_name)
    rng = np.random.default_rng(100 + message.frame_id)
    data = rng.integers(0, 256, size=(32, max(message.length, 64)), dtype=np.uint8)

    decoder = MessageVectorDecoder(message, _KWARGS)
    result = decoder.decode(data)

    assert decoder.fully_fast is True
    for row in range(len(data)):
        ref = message.decode(data[row, :message.length].tobytes(), **_KWARGS)
        for sig_name, ref_val in ref.items():
            got = float(result[sig_name][1][row])
            assert np.isclose(got, float(ref_val), rtol=1e-6, atol=1e-9), (
                f"{msg_name}.{sig_name}[{row}]: got={got}, expected={ref_val}"
            )


def test_motorola_big_endian_multiplexed_is_fast_and_matches_cantools(be_db):
    message = be_db.get_message_by_name('BEMux')
    rng = np.random.default_rng(305)
    data = rng.integers(0, 256, size=(24, 64), dtype=np.uint8)
    # Mix valid (0, 1) and undefined (2) mux selector values in upper nibble of byte 0
    for i in range(len(data)):
        sel = (0, 1, 2)[i % 3]
        data[i, 0] = (data[i, 0] & 0x0F) | (sel << 4)

    decoder = MessageVectorDecoder(message, _KWARGS)
    result = decoder.decode(data)

    assert decoder.fully_fast is True
    for row in range(len(data)):
        sel = (data[row, 0] >> 4) & 0x0F
        if sel in (0, 1):
            ref = message.decode(data[row, :message.length].tobytes(), **_KWARGS)
            for sig_name, (_ext, arr) in result.items():
                got = float(arr[row])
                if sig_name in ref:
                    assert np.isclose(got, float(ref[sig_name]), rtol=1e-6, atol=1e-9)
                else:
                    assert np.isnan(got)
        else:
            assert not np.isnan(result['Mux'][1][row])
            assert not np.isnan(result['Common'][1][row])
            assert np.isnan(result['Branch0'][1][row])
            assert np.isnan(result['Branch1'][1][row])
