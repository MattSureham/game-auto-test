"""Input modules: PostMessage injection, SendInput fallback, scan codes, timing."""
from game_auto_test.input.postmessage import PostMessageAdapter
from game_auto_test.input.sendinput import SendInputAdapter
from game_auto_test.input.scan_codes import make_lparam, vk_to_scancode, is_extended_key
from game_auto_test.input.timings import TimingController, MousePathGenerator, TimingProfile

__all__ = [
    "PostMessageAdapter",
    "SendInputAdapter",
    "make_lparam",
    "vk_to_scancode",
    "is_extended_key",
    "TimingController",
    "MousePathGenerator",
    "TimingProfile",
]
