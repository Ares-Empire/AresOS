"""Process setup shared by the two home entries."""

import os

__all__ = ['take_token', 'Allocator']


def take_token():
    token = os.environ.get('ARESOS_VIEW_TOKEN', '')
    # os.unsetenv also clears entries inherited by libc that Python may never have recorded.
    for name in ('ARESOS_VIEW_TOKEN', 'LD_PRELOAD'):
        os.environ.pop(name, None)
        os.unsetenv(name)
    return token


class Allocator:
    """glibc's allocator, set for a program that draws a full-screen picture now and then and rests in between."""

    def __init__(self):
        import ctypes

        try:
            self.libc = ctypes.CDLL('libc.so.6')
            # GSK's Cairo renderer replays the drawing into a full-window temporary picture (about 8 MiB) every
            # frame. glibc serves the first with mmap and, when it is freed, raises its mmap threshold to that size,
            # so from the second frame on the temporary lands in the heap, which keeps the freed space for good. A
            # fixed threshold (the default 128 KiB) turns that adjustment off: large temporaries come and go.
            self.libc.mallopt(-3, 128 * 1024)   # M_MMAP_THRESHOLD
        except (OSError, AttributeError):
            self.libc = None   # not glibc: nothing to adjust

    def trim(self):
        """Give the heap's free pages back. Typing and the finder's rows leave free space in the heap that glibc
        keeps; trimmed once the screen has settled, the resting number stays where it was (REVIEW-1 finding 4)."""
        if self.libc is not None:
            self.libc.malloc_trim(0)
