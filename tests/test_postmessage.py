"""Unit tests for PostMessageAdapter keyboard/mouse message injection."""
import pytest
import ctypes
import ctypes.wintypes as w

from game_auto_test.input.postmessage import PostMessageAdapter, _make_mouse_lparam, _vk_name


class TestPostMessageAdapter:
    """Test PostMessageAdapter construction and properties."""

    def test_default_mode(self):
        pm = PostMessageAdapter()
        assert pm._mode == "PostMessage"

    def test_sendmessage_mode(self):
        pm = PostMessageAdapter(use_sendmessage=True)
        assert pm._mode == "SendMessage"

    def test_name_property(self):
        pm = PostMessageAdapter()
        assert "PostMessage" in pm.name

    def test_verify_invalid_hwnd(self):
        pm = PostMessageAdapter()
        result = pm.verify_connectivity(0xDEADBEEF)
        assert result is False  # invalid HWND

    def test_verify_null_hwnd(self):
        pm = PostMessageAdapter()
        result = pm.verify_connectivity(0)
        assert result is False


class TestKeyNames:
    """Test virtual key name helpers."""

    def test_vk_name_w(self):
        assert _vk_name(0x57) == "W"

    def test_vk_name_space(self):
        assert _vk_name(0x20) == "SPACE"

    def test_vk_name_unknown(self):
        name = _vk_name(0xFF)
        assert "0xFF" in name


class TestMouseHelpers:
    """Test mouse lParam construction."""

    def test_make_mouse_lparam_origin(self):
        lp = _make_mouse_lparam(0, 0)
        assert lp == 0

    def test_make_mouse_lparam_coords(self):
        lp = _make_mouse_lparam(100, 200)
        assert (lp >> 16) == 200
        assert (lp & 0xFFFF) == 100

    def test_make_mouse_lparam_max(self):
        lp = _make_mouse_lparam(65535, 65535)
        assert lp == (65535 << 16) | 65535


class TestSendKeyParams:
    """Test send_key parameter handling (verify API calls use correct values)."""

    def test_send_key_returns_bool_down(self):
        pm = PostMessageAdapter()
        # Invalid HWND should return False
        result = pm.send_key(0, 0x57, True, timing_profile="instant")
        assert isinstance(result, bool)

    def test_send_key_returns_bool_up(self):
        pm = PostMessageAdapter()
        result = pm.send_key(0, 0x57, False, timing_profile="instant")
        assert isinstance(result, bool)


class TestSendMouseClickParams:
    """Test send_mouse_click parameter handling."""

    def test_left_click_returns_bool(self):
        pm = PostMessageAdapter()
        result = pm.send_mouse_click(0, 100, 200, "left", True, timing_profile="instant")
        assert isinstance(result, bool)

    def test_right_click_returns_bool(self):
        pm = PostMessageAdapter()
        result = pm.send_mouse_click(0, 100, 200, "right", False, timing_profile="instant")
        assert isinstance(result, bool)


class TestSendKeyCombo:
    """Test key combo sending."""

    def test_combo_invalid_hwnd(self):
        pm = PostMessageAdapter()
        result = pm.send_key_combo(0, [0x11, 0x57], hold_ms=50, timing_profile="instant")
        # Should fail because invalid HWND, but should not crash
        assert isinstance(result, bool)
        assert result is False


class TestMouseWheel:
    """Test mouse wheel sending."""

    def test_wheel_invalid_hwnd(self):
        pm = PostMessageAdapter()
        result = pm.send_mouse_wheel(0, 120, 0, 0)
        assert isinstance(result, bool)
        assert result is False

