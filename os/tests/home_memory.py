"""Compare five alternating native and laptop home runs in private software labwc sessions."""

import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
import time

from home_headless import HomeHeadless, ScreensHelper, screens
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
    with scratch() as directory:
        root = Path(directory)
        helper = ScreensHelper(root / 'shell.sock', screens())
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
            time.sleep(SETTLE)
            proc = Path('/proc') / str(gui.pid)
            shown = sample_home(proc)

            helper.send_screens(screens(world='awake', on_output=True))
            time.sleep(SETTLE)
            hidden = sample_home(proc)
            if 'gdk-wayland' in (proc / 'smaps').read_text() or gui.layers():
                raise RuntimeError('the home retained a picture surface or gdk-wayland mapping while awake')
            return shown, hidden, [first, smaller, restored]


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
    pairs = []
    for pair in range(1, 6):
        shown, hidden, frames = native()
        baseline = laptop()
        pairs.append((shown, hidden, baseline))
        print(json.dumps(dict(pair=pair, frame_commit_trace_lines=frames, shown=metrics(shown),
                              hidden=metrics(hidden), hidden_gdk_wayland_mappings=0,
                              laptop=metrics(baseline))), flush=True)

    shown_median = median(shown['Pss_Anon'] for shown, _, _ in pairs)
    bound = median(baseline['Pss_Anon'] for _, _, baseline in pairs)
    passed = shown_median <= bound
    print(json.dumps(dict(anon_median_kib=shown_median, bound_kib=bound, passed=passed)), flush=True)
    if not passed:
        # Keep the largest individual mappings and aggregated files from every run.
        for pair, readings in enumerate(pairs, 1):
            for state, reading in zip(('shown', 'hidden', 'laptop'), readings):
                diagnostic = dict(pair=pair, state=state, mappings=reading['mappings'], files=reading['files'][:10])
                print(json.dumps(diagnostic).replace(str(ROOT) + '/', ''), flush=True)
    return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(main())
