"""Unit tests for input modules."""
import pytest
from game_auto_test.input.scan_codes import make_lparam, vk_to_scancode, is_extended_key


class TestScanCodes:
    def test_vk_to_scancode_w(self):
        sc = vk_to_scancode(0x57)  # W
        assert sc == 0x11

    def test_vk_to_scancode_enter(self):
        sc = vk_to_scancode(0x0D)  # ENTER
        assert sc == 0x1C

    def test_is_extended_right_ctrl(self):
        assert is_extended_key(0xA3) is True

    def test_is_extended_normal_key(self):
        assert is_extended_key(0x57) is False

    def test_is_extended_arrows(self):
        assert is_extended_key(0x25) is True  # LEFT
        assert is_extended_key(0x26) is True  # UP


class TestLParam:
    def test_make_lparam_basic_keydown(self):
        lparam = make_lparam(vk_code=0x57, repeat_count=0)  # W down
        scan_code = lparam >> 16 & 0xFF
        assert scan_code == 0x11  # W scan code
        assert (lparam & 0x80000000) == 0  # not transition

    def test_make_lparam_keyup(self):
        lparam = make_lparam(
            vk_code=0x57,
            transition_state=True,
            previous_state=True,
        )
        assert lparam & 0x80000000  # transition bit set
        assert lparam & 0x40000000  # previous state bit set

    def test_make_lparam_extended_key(self):
        lparam = make_lparam(vk_code=0x25, extended=True)  # LEFT arrow
        assert lparam & 0x01000000  # extended bit set
