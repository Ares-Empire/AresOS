"""The desktop's icon files, sandboxed decoder, surfaces and worker."""

import os
import selectors
import signal
import stat
import struct
import subprocess
import sys
import threading
import time


MAX_ICON = 1024 * 1024
MAX_ICON_SIDE = 512
PNG_HEADER = b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR'
FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def read_regular(path, *, dir_fd=None, limit=None):
    fd = os.open(path, FILE_FLAGS, dir_fd=dir_fd)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or (limit is not None and info.st_size > limit):
            raise ValueError('resource refused')
        data = stream.read() if limit is None else stream.read(limit + 1)
        if limit is not None and len(data) > limit:
            raise ValueError('resource refused')
        return data


def read_icon(path):
    """53c's checks on a catalogue icon, on the opened file: an absolute path to a regular file (not a symlink) of at
    most 1 MiB, holding a PNG of at most 512 x 512. Returns the bytes; the decoder never sees the path."""
    if not isinstance(path, str) or not os.path.isabs(path):
        raise ValueError('icon refused')
    png = read_regular(path, limit=MAX_ICON)
    if not png.startswith(PNG_HEADER) or len(png) < 24:
        raise ValueError('icon refused')
    width, height = struct.unpack_from('>II', png, 16)
    if not (0 < width <= MAX_ICON_SIDE and 0 < height <= MAX_ICON_SIDE):
        raise ValueError('icon refused')
    return png


# The decoder runs in a short-lived child (python3 -I -S -c in bubblewrap, below), outside the process that holds the
# view credential. It reads a PNG's bytes from stdin and writes width, height and RGBA rows; PNG only, non-interlaced,
# at most 512 x 512.
PNG_DECODER = r"""
import struct, sys, zlib


def main():
    data = sys.stdin.buffer.read((1 << 20) + 1)
    if len(data) > 1 << 20 or data[:8] != b'\x89PNG\r\n\x1a\n':
        return 1
    at, header, palette, alpha, idat = 8, None, b'', b'', bytearray()
    while True:
        if at + 12 > len(data):
            return 1
        size, kind = struct.unpack_from('>I4s', data, at)
        if at + 12 + size > len(data):
            return 1
        body = data[at + 8:at + 8 + size]
        if zlib.crc32(kind + body) != struct.unpack_from('>I', data, at + 8 + size)[0]:
            return 1
        at += 12 + size
        if header is None and kind != b'IHDR':
            return 1
        if kind == b'IHDR':
            header = struct.unpack('>IIBBBBB', body)
        elif kind == b'PLTE':
            palette = body
        elif kind == b'tRNS':
            alpha = body
        elif kind == b'IDAT':
            idat += body
        elif kind == b'IEND':
            break
    width, height, depth, colour, compression, filtering, interlace = header
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(colour)
    if (not 0 < width <= 512 or not 0 < height <= 512 or channels is None or compression or filtering or interlace
            or depth not in ((1, 2, 4, 8) if colour == 3 else (1, 2, 4, 8, 16) if colour == 0 else (8, 16))
            or (colour == 3 and not palette)):
        return 1
    bits = channels * depth
    stride, step = (width * bits + 7) // 8, max(1, bits // 8)
    raw = zlib.decompressobj().decompress(bytes(idat), height * (stride + 1) + 1)
    if len(raw) != height * (stride + 1):
        return 1
    if colour == 3:
        table = [palette[3 * i:3 * i + 3] + (alpha[i:i + 1] or b'\xff') for i in range(len(palette) // 3)]
    out, previous = bytearray(), bytearray(stride)
    for y in range(height):
        kind, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        if kind == 1:
            for i in range(step, stride):
                line[i] = (line[i] + line[i - step]) & 255
        elif kind == 2:
            for i in range(stride):
                line[i] = (line[i] + previous[i]) & 255
        elif kind == 3:
            for i in range(stride):
                line[i] = (line[i] + ((line[i - step] if i >= step else 0) + previous[i]) // 2) & 255
        elif kind == 4:
            for i in range(stride):
                a, b = (line[i - step] if i >= step else 0), previous[i]
                c = previous[i - step] if i >= step else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        elif kind:
            return 1
        previous = line
        samples = line[0::2] if depth == 16 else bytes(line)
        if depth < 8:
            mask, per = (1 << depth) - 1, 8 // depth
            samples = bytes((byte >> (8 - depth * (k + 1))) & mask for byte in samples for k in range(per))[:width]
            if colour == 0:
                samples = bytes(value * 255 // mask for value in samples)
        pixels = bytearray(width * 4)
        if colour == 6:
            pixels[:] = samples
        elif colour == 2:
            pixels[0::4], pixels[1::4], pixels[2::4] = samples[0::3], samples[1::3], samples[2::3]
            pixels[3::4] = b'\xff' * width
        elif colour == 0:
            pixels[0::4] = pixels[1::4] = pixels[2::4] = samples
            pixels[3::4] = b'\xff' * width
        elif colour == 4:
            pixels[0::4] = pixels[1::4] = pixels[2::4] = samples[0::2]
            pixels[3::4] = samples[1::2]
        else:
            for x, index in enumerate(samples):
                if index >= len(table):
                    return 1
                pixels[4 * x:4 * x + 4] = table[index]
        out += pixels
    sys.stdout.buffer.write(struct.pack('>II', width, height) + out)
    return 0


sys.exit(main())
"""


BWRAP = '/usr/bin/bwrap'
# What the decoder may write back: its 8-byte size and at most 512 x 512 RGBA. Checked while reading, so a wrong child
# never makes the home buffer more.
MAX_DECODED = 8 + MAX_ICON_SIDE * MAX_ICON_SIDE * 4


def decoder_runtime():
    """The folders the decoder's Python needs, read-only: its standard library and the shared libraries. Fedora keeps
    both in /usr/lib64 (as the helper's icon worker mounts it); Debian keeps the library in /usr/lib."""
    library = os.path.realpath(os.path.dirname(os.__file__))
    folders = [folder for folder in ('/usr/lib64', '/usr/lib') if os.path.isdir(folder)
               and (folder == '/usr/lib64' or library.startswith(folder + '/'))]
    if not any(library.startswith(folder + '/') for folder in folders):
        folders.append(os.path.realpath(sys.base_prefix))   # a Python of its own, outside /usr
    return folders


def decoder_command(script, *arguments, bwrap=BWRAP):
    """script run by this Python in bubblewrap, as the helper runs its icon converter: no network, no other
    process, no host runtime folder, home or /proc; only the runtime above, a private /dev and an empty /tmp."""
    python = os.path.realpath(sys.executable or '/usr/bin/python3')
    command = [bwrap, '--unshare-all', '--die-with-parent', '--new-session', '--cap-drop', 'ALL']
    for folder in decoder_runtime():
        command += ['--ro-bind', folder, folder]
        if folder in ('/usr/lib64', '/usr/lib'):
            command += ['--symlink', folder[1:], folder[4:]]
    return [*command, '--ro-bind', python, python, '--dev', '/dev', '--dir', '/tmp', '--chdir', '/', '--clearenv',
            '--setenv', 'PATH', '/usr/bin', '--setenv', 'LC_ALL', 'C', '--', python, '-I', '-S', '-c', script,
            *arguments]


def run_sandboxed(command, data, limit, timeout):
    """The command's output for data on its stdin, read under the limit and the deadline; its whole process group
    ends after. Without the sandbox tool nothing runs: the caller shows no icon rather than decode unsandboxed."""
    if not os.access(command[0], os.X_OK):
        raise FileNotFoundError(f'sandbox not found: {command[0]}')
    # The input comes from a memory file, so the child never waits on the home to write while the home waits to read.
    source = os.memfd_create('aresos-icon', os.MFD_CLOEXEC)
    try:
        os.write(source, data)
        os.lseek(source, 0, os.SEEK_SET)
        proc = subprocess.Popen(command, stdin=source, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                env={'PATH': '/usr/bin', 'LC_ALL': 'C'}, close_fds=True, start_new_session=True)
    finally:
        os.close(source)
    output, deadline = bytearray(), time.monotonic() + timeout
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(command[:1], timeout)
                if not selector.select(remaining):
                    continue
                chunk = os.read(proc.stdout.fileno(), 65536)
                if not chunk:
                    break
                if len(output) + len(chunk) > limit:
                    raise ValueError('icon decoder output too large')
                output += chunk
        if proc.wait(timeout=max(0.001, deadline - time.monotonic())):
            raise ValueError('icon decoder failed')
        return bytes(output)
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()
        proc.stdout.close()


def decode_png(png, timeout=5, bwrap=BWRAP):
    """(width, height, RGBA) from the decoder child in its sandbox. It gets the PNG's bytes on stdin, never the path."""
    output = run_sandboxed(decoder_command(PNG_DECODER, bwrap=bwrap), png, MAX_DECODED, timeout)
    if len(output) < 8:
        raise ValueError('icon decoder failed')
    width, height = struct.unpack_from('>II', output)
    if not (0 < width <= MAX_ICON_SIDE and 0 < height <= MAX_ICON_SIDE) or len(output) != 8 + width * height * 4:
        raise ValueError('icon decoder failed')
    return width, height, output[8:]


ICON_SIZE = 48   # a finder icon is kept at twice its 24 px, for scaled screens


def icon_surface(cairo, width, height, rgba):
    """The decoded icon contained and centred in ICON_SIZE (object-fit: contain). Cairo premultiplies it: the colour
    goes in as RGB24 and the alpha as an A8 mask."""
    colour = bytearray(width * height * 4)
    if sys.byteorder == 'little':
        colour[0::4], colour[1::4], colour[2::4] = rgba[2::4], rgba[1::4], rgba[0::4]
    else:
        colour[1::4], colour[2::4], colour[3::4] = rgba[0::4], rgba[1::4], rgba[2::4]
    stride = cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_A8, width)
    alpha = bytearray(stride * height)
    for row in range(height):
        alpha[row * stride:row * stride + width] = rgba[row * width * 4 + 3:(row + 1) * width * 4:4]
    source = cairo.SurfacePattern(cairo.ImageSurface.create_for_data(colour, cairo.FORMAT_RGB24, width, height,
                                                                     width * 4))
    mask = cairo.SurfacePattern(cairo.ImageSurface.create_for_data(alpha, cairo.FORMAT_A8, width, height, stride))
    icon = cairo.ImageSurface(cairo.FORMAT_ARGB32, ICON_SIZE, ICON_SIZE)
    cr = cairo.Context(icon)
    scale = min(ICON_SIZE / width, ICON_SIZE / height)
    cr.translate((ICON_SIZE - width * scale) / 2, (ICON_SIZE - height * scale) / 2)
    cr.scale(scale, scale)
    # Smooth scaling that stops at the icon's own edges, as a browser's: padded, then clipped to the icon.
    for pattern in (source, mask):
        pattern.set_filter(cairo.FILTER_GOOD)
        pattern.set_extend(cairo.EXTEND_PAD)
    cr.rectangle(0, 0, width, height)
    cr.clip()
    cr.set_source(source)
    cr.mask(mask)
    icon.flush()
    return icon


class IconWorker:
    """One thread decodes the finder's icons, one at a time. Only the rows shown now are wanted: each draw's rows
    replace the queue (at most the five rows; none once the finder is cleared), a result for a row no longer shown
    is dropped, and a failed icon is not tried again until the catalogue changes. Failures count per catalogue
    generation: one that comes back from before a new catalogue is tried again against it."""

    def __init__(self, decode, deliver, start=None):
        # decode(path) -> surface, on the worker; deliver(callback) runs callback on the GTK thread.
        self.decode, self.deliver = decode, deliver
        self.start = start or (lambda target: threading.Thread(target=target, daemon=True).start())
        self.condition = threading.Condition()
        self.wanted, self.shown, self.pending, self.failed = [], {}, set(), set()
        self.started, self.generation = False, 0

    def show(self, rows, held):
        """rows: (app id, icon path) for the rows shown now; held(app id, path) is whether its picture is kept."""
        with self.condition:
            self.shown = dict(rows)
            self.wanted = [job for job in rows if job not in self.pending and job not in self.failed
                           and not held(*job)]
            if self.wanted:
                if not self.started:
                    self.started = True
                    self.start(self.run)
                self.condition.notify()

    def forget_failures(self):
        """A new catalogue: icons that failed may work now."""
        with self.condition:
            self.generation += 1
            self.failed.clear()

    def run(self):
        while self.step():
            pass

    def step(self, block=True):
        with self.condition:
            while not self.wanted:
                if not block:
                    return False
                self.condition.wait()
            job = self.wanted.pop(0)
            self.pending.add(job)
            generation = self.generation
        try:
            surface = self.decode(job[1])
        except (OSError, ValueError, subprocess.SubprocessError):
            surface = None   # the row keeps its plain square
        self.deliver(lambda: self.finish(job, surface, generation))
        return True

    def finish(self, job, surface, generation):
        """On the GTK thread: (job, surface) to keep, or (None, None) for a failure or a row no longer shown
        (dropped). A failure is remembered only against the catalogue it was tried with; one from an older
        catalogue is queued again while its row is shown."""
        with self.condition:
            self.pending.discard(job)
            shown = self.shown.get(job[0]) == job[1]
            if surface is None:
                if generation == self.generation:
                    self.failed.add(job)
                elif shown and job not in self.wanted:
                    self.wanted.append(job)
                    self.condition.notify()
            elif shown:
                return job, surface
            return None, None
