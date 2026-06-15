import pytest

from bintools import bindiffmap


def test_map_modes_identify_byte_and_bit_stability():
    buffers = [
        bytes([0x41, 0x00, 0xF0, 0x01]),
        bytes([0x41, 0x02, 0xF0, 0x03]),
    ]
    n = 4

    assert bytes(bindiffmap.map_eq(buffers, n)) == bytes([0xFF, 0x00, 0xFF, 0x00])
    assert bytes(bindiffmap.map_values(buffers, n)) == bytes([0x41, 0x00, 0xF0, 0x00])
    assert bytes(bindiffmap.map_and(buffers, n)) == bytes([0x41, 0x00, 0xF0, 0x01])
    assert bytes(bindiffmap.map_or(buffers, n)) == bytes([0x41, 0x02, 0xF0, 0x03])
    assert bytes(bindiffmap.map_fixed(buffers, n)) == bytes([0xFF, 0xFD, 0xFF, 0xFD])


def test_zero_map_marks_only_offsets_zero_in_every_input():
    buffers = [
        bytes([0x00, 0x10, 0x00]),
        bytes([0x00, 0x00, 0x20]),
    ]

    assert bytes(bindiffmap.map_zero(buffers, 3)) == bytes([0xFF, 0x00, 0x00])


def test_align_truncates_by_default_and_can_pad_to_longest():
    buffers = [b"abcdef", b"xyz"]

    truncated, truncated_len = bindiffmap.align(buffers, pad=False, pad_byte=0)
    padded, padded_len = bindiffmap.align(buffers, pad=True, pad_byte=0x2E)

    assert truncated == [b"abc", b"xyz"]
    assert truncated_len == 3
    assert padded == [b"abcdef", b"xyz..."]
    assert padded_len == 6


def test_apply_mask_zeroes_offsets_beyond_mask_length():
    result = bytearray([0xFF, 0xF0, 0x0F, 0xAA])

    masked = bindiffmap.apply_mask(result, bytes([0x0F, 0xFF]), 4)

    assert bytes(masked) == bytes([0x0F, 0xF0, 0x00, 0x00])


def test_byte_arg_accepts_integer_syntax_and_rejects_out_of_range():
    assert bindiffmap.byte_arg("0xff") == 0xFF
    assert bindiffmap.byte_arg("17") == 17

    with pytest.raises(Exception):
        bindiffmap.byte_arg("0x100")


def test_accumulator_updates_cross_batch_state(tmp_path):
    prefix = tmp_path / "state"

    acc, n = bindiffmap.update_accumulator(
        str(prefix),
        [bytes([0x41, 0x01, 0x10]), bytes([0x41, 0x02, 0x10])],
        3,
    )
    assert n == 3
    assert bytes(acc["eq"]) == bytes([0xFF, 0x00, 0xFF])

    acc, n = bindiffmap.update_accumulator(
        str(prefix),
        [bytes([0x41, 0x03, 0x11]), bytes([0x41, 0x04, 0x11])],
        3,
    )

    assert n == 3
    assert bytes(acc["eq"]) == bytes([0xFF, 0x00, 0x00])
    assert bytes(acc["values"]) == bytes([0x41, 0x00, 0x00])
    assert bytes(acc["zero"]) == bytes([0x00, 0x00, 0x00])


def test_accumulator_rejects_partial_state(tmp_path):
    prefix = tmp_path / "broken"
    (tmp_path / "broken.and").write_bytes(b"\xff")

    with pytest.raises(RuntimeError, match="incomplete accumulator state"):
        bindiffmap.update_accumulator(str(prefix), [b"a", b"a"], 1)
