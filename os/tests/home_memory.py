"""Compare five alternating native and laptop home runs in private software labwc sessions.

Package 366: each native run opens the search once (a virtual keyboard on the seat, as a real session has) and closes
it with Escape before the picture's sample, so the bound covers the search's Pango, PangoCairo and pycairo and its
start-up text layout at rest. The search open is reported as well."""

import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
import time

from home_headless import HomeHeadless, screens
from laptop_home_headless import ROOT, scratch, wait_for
from laptop_home_memory import missing, sample

FULL = (1920, 1080)
SMALL = (1280, 720)
SETTLE = 15
BUFFER = re.compile(r'\.create_buffer\(new id wl_buffer(#\d+), \d+, (\d+), (\d+),')
PICTURE = re.compile(r'\.get_layer_surface\(new id zwlr_layer_surface_v1#\d+, (wl_surface#\d+), '
                     r'wl_output#\d+, 0, "aresos-picture"\)')
ATTACH = re.compile(r'(wl_surface#\d+)\.attach\(wl_buffer(#\d+),')
COMMIT = re.compile(r'(wl_surface#\d+)\.commit\(')
METRICS = ('Pss', 'Pss_Anon', 'Pss_File', 'Pss_Shmem', 'buffers', 'buffers_kib')
OPENED = dict(op='view_focus', focused=True, surface='search')
CLOSED = dict(op='view_focus', focused=False, surface='search')


def picture_frame(trace, size, after=0):
    """Find a fresh picture commit with a buffer drawn at the requested dimensions."""
    buffers, pictures, attached = {}, set(), {}
    for number, line in enumerate(trace.splitlines(), 1):
        if match := BUFFER.search(line):
            buffers[match[1]] = (int(match[2]), int(match[3]))
        elif match := PICTURE.search(line):
            pictures.add(match[1])
        elif (match := ATTACH.search(line)) and match[1] in pictures:
            attached[match[1]] = buffers.get(match[2])
        elif (match := COMMIT.search(line)) and attached.pop(match[1], None) == size and number > after:
            return number


def sample_home(proc):
    reading = sample(int(proc.name))
    for line in (proc / 'smaps_rollup').read_text().splitlines():
        if line.startswith('Pss_Shmem:'):
            reading['Pss_Shmem'] = int(line.split()[1])
            return reading
    raise RuntimeError('smaps_rollup has no Pss_Shmem')


def native():
    # The search's 1.3 stand-in (its grants, the catalogue's pages, view_focus and view_alive answered).
    from test_aresos_home import SearchHelper

    with scratch() as directory:
        root = Path(directory)
        helper = SearchHelper(root / 'shell.sock', page_size=100)
        helper.first = [screens()]
        with helper, HomeHeadless(root, helper.path) as gui:
            if not gui.parent()['drm_hidden']:
                raise RuntimeError('host graphics devices are visible inside the measurement')
            gui.start_home()
            wait_for(lambda: helper.requests)
            first = wait_for(lambda: picture_frame(gui.log_text(), FULL))
            gui.output_mode('1280x720')
            smaller = wait_for(lambda: picture_frame(gui.log_text(), SMALL, first))
            gui.output_mode('1920x1080')
            restored = wait_for(lambda: picture_frame(gui.log_text(), FULL, smaller))
            proc = Path('/proc') / str(gui.pid)
            with gui.virtual_input() as device:
                helper.emit('search_requested')
                wait_for(lambda: OPENED in helper.sent())
                time.sleep(SETTLE)
                opened = sample_home(proc)
                device.press('Escape')
                wait_for(lambda: CLOSED in helper.sent())
            if [record['gone'] is None for record in gui.surfaces('aresos-search')] != [False]:
                raise RuntimeError('the search did not open and close exactly once')
            time.sleep(SETTLE)
            shown = sample_home(proc)

            helper.send(screens(world='awake', on_output=True))
            time.sleep(SETTLE)
            hidden = sample_home(proc)
            if 'gdk-wayland' in (proc / 'smaps').read_text() or gui.layers():
                raise RuntimeError('the home retained a picture surface or gdk-wayland mapping while awake')
            return opened, shown, hidden, [first, smaller, restored]


def laptop():
    script = Path(__file__).with_name('laptop_home_memory.py')
    output = subprocess.check_output([sys.executable, str(script), '--runs', '1'], text=True)
    reading, _summary = output.splitlines()
    return json.loads(reading)


def metrics(reading):
    return {field: reading[field] for field in METRICS if field in reading}


def main():
    if lacking := missing():
        raise RuntimeError('missing measurement dependencies: ' + ', '.join(lacking))
    pairs, opens = [], []
    for pair in range(1, 6):
        opened, shown, hidden, frames = native()
        baseline = laptop()
        pairs.append((shown, hidden, baseline))
        opens.append(opened)
        print(json.dumps(dict(pair=pair, frame_commit_trace_lines=frames, search_open=metrics(opened),
                              shown=metrics(shown),
                              hidden=metrics(hidden), hidden_gdk_wayland_mappings=0,
                              laptop=metrics(baseline))), flush=True)

    shown_median = median(shown['Pss_Anon'] for shown, _, _ in pairs)
    bound = median(baseline['Pss_Anon'] for _, _, baseline in pairs)
    passed = shown_median <= bound
    print(json.dumps(dict(anon_median_kib=shown_median, bound_kib=bound, passed=passed,
                          search_open_anon_median_kib=median(opened['Pss_Anon'] for opened in opens))), flush=True)
    if not passed:
        # Keep the largest individual mappings and aggregated files from every run.
        for pair, readings in enumerate(pairs, 1):
            for state, reading in zip(('shown', 'hidden', 'laptop'), readings):
                diagnostic = dict(pair=pair, state=state, mappings=reading['mappings'], files=reading['files'][:10])
                print(json.dumps(diagnostic).replace(str(ROOT) + '/', ''), flush=True)
    return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(main())
