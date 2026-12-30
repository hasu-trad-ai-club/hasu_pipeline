"""Offline auditor for Hasu H3 two-pass 24 fps sequences. Does not submit jobs."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import wave

try:
    import av
except ImportError:
    av = None


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(path):
    with path.open('rb') as f:
        h = hashlib.sha256()
        for data in iter(lambda: f.read(1024 * 1024), b''):
            h.update(data)
        return h.hexdigest()


def probe(path, frames, size=None):
    if av is not None:
        with av.open(str(path)) as container:
            video = container.streams.video[0]
            if video.frames and video.average_rate:
                require(video.frames == frames and video.average_rate == 24,
                        f'{path}: wrong duration or rate')
                if size:
                    require([video.width, video.height] == list(size), f'{path}: wrong dimensions')
                return
    data = subprocess.check_output([
        'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
        'stream=nb_frames,width,height,avg_frame_rate', '-of', 'json', str(path)])
    stream, = json.loads(data)['streams']
    require((int(stream['nb_frames']), stream['avg_frame_rate']) == (frames, '24/1'),
            f'{path}: wrong duration or rate')
    if size:
        require([stream['width'], stream['height']] == list(size), f'{path}: wrong dimensions')


def verify_graph(g, row):
    """Validate numbering, guide bindings and pass-2 topology before reserving a GPU."""
    key = row['id']
    inputs = g['9']['inputs']
    frames = row['frames']
    require(inputs['length'] == frames and 5 <= frames <= 362 and (frames-5) % 17 == 0,
            f'{key}: invalid 17k+5 frame count')
    require(0 <= row['trim'] <= frames - (row['out']-row['in']), f'{key}: illegal trim')
    expected = set()
    for group, label in [('image', 'Picture'), ('video', 'Video')]:
        prefix = f'ref_{group}s.ref_{group}_'
        ids = sorted(int(k[len(prefix):]) for k in inputs if k.startswith(prefix))
        require(ids == list(range(len(ids))), f'{key}: reference gap')
        expected.update(f'{label} {i+1}' for i in ids)
    actual = set(re.findall(r'<((?:Picture|Video) \d+)>', inputs['prompt']))
    require(expected == actual, f'{key}: unbound reference {expected ^ actual}')
    assets, visiting, seen = [], set(), set()
    def visit(node):
        require(node in g and node not in visiting, f'{key}: cycle or missing link {node}')
        if node in seen:
            return
        visiting.add(node)
        item = g[node]
        args = item['inputs']
        for value in args.values():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str):
                visit(value[0])
        kind = item['class_type']
        loaders = {'LoadImage':'image', 'LoadAudio':'audio', 'LoadVideo':'file'}
        if kind in loaders:
            assets.append(args[loaders[kind]])
        if kind == 'MiniMaxH3AddGuide':
            require(-frames <= args['frame_idx'] < frames, f'{key}: guide outside timeline')
        visiting.remove(node)
        seen.add(node)
    for node in ('17', '91'):
        visit(node)
    require(sorted(assets) == sorted(row['inputs']), f'{key}: input binding mismatch')
    require(g['81']['inputs']['samples'] == ['14', 0] and
            g['88']['inputs']['latent_image'] == ['81', 0] and
            g['89']['inputs']['samples'] == ['88', 0] and
            g['91']['inputs']['video'] == ['90', 0], f'{key}: broken pass 2')
    sigmas = list(map(float, g['86']['inputs']['sigmas'].split(',')))
    require(len(sigmas) >= 2 and all(x > y for x,y in zip(sigmas, sigmas[1:])) and
            sigmas[-1] == 0, f'{key}: invalid refine schedule')
    sizes = []
    for node in ('9', '81'):
        dims = [g[node]['inputs'][k] for k in ('width','height')]
        require(all(d > 0 and d % 32 == 0 for d in dims), f'{key}: off canvas grid')
        sizes.append(dims)
    require(sizes[0][0]*sizes[1][1] == sizes[1][0]*sizes[0][1], f'{key}: aspect change')
    return sizes


def verify(root, check_media=True):
    p = root/'production'
    seq = read(p/'sequence.json')
    require(seq['version'] == 'hasu-h3/1' and seq['fps'] == 24, 'unexpected profile')
    selected = read(p/'completed.json') if (p/'completed.json').exists() else {}
    cursor = seq['stage_start']
    ready, pending, ids = [], [], set()
    assets = seq['assets']
    for name, value in assets.items():
        require(Path(name).name == name, f'illegal asset name {name}')
        if check_media:
            require(digest(root/'input'/name) == value, f'asset changed: {name}')
    for row in seq['shots']:
        key = row['id']
        require(re.fullmatch('[A-Z][0-9]{2,4}', key) and key not in ids, f'duplicate or invalid ID {key}')
        ids.add(key)
        require(row['in'] == cursor and row['out'] > cursor, f'timeline gap or overlap at {key}')
        cursor = row['out']
        path = p/'plans'/(key+'.api.json')
        require(digest(path) == row['plan_sha256'], f'{key}: graph changed')
        graph = read(path)
        sizes = verify_graph(graph, row)
        require(set(row['inputs']) <= set(assets), f'{key}: unknown input')
        if check_media:
            for name in row['inputs']:
                if name.endswith('.mp4'):
                    probe(root/'input'/name, row['frames'])
            audio = graph['51']['inputs']['audio']
            with wave.open(str(root/'input'/audio)) as wav, wave.open(str(root/seq['master'])) as master:
                require(all(w.getframerate()==48000 and w.getnchannels()==2 and
                            w.getsampwidth()==2 for w in (wav,master)), f'{key}: bad PCM format')
                n = row['frames']*2000
                master.setpos((row['in']-row['trim'])*2000)
                require(wav.getnframes()==n and wav.readframes(n)==master.readframes(n),
                        f'{key}: PCM does not match master')
        if key in selected:
            rec = selected[key]
            require(rec['plan_sha256']==row['plan_sha256'], f'{key}: render is stale')
            if check_media:
                require(digest(p/(key+'_dual.api.json'))==rec['execution_sha256'], f'{key}: actual graph changed')
                for size, suffix in zip(sizes, ('','_hi')):
                    file = root/'rushes'/(key+'_dual'+suffix+'.mp4')
                    require(digest(file)==rec['raw'][suffix], f'{key}: media changed')
                    probe(file,row['frames'],size)
            ready.append(key)
        else:
            pending.append(key)
    require(set(selected)<=ids,'unknown render in ledger')
    return dict(shots=len(ids),assets=len(assets),frames=cursor-seq['stage_start'],
                ready=ready,pending=pending,media_checked=check_media)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('project',type=Path)
    cli.add_argument('--graphs-only',action='store_true')
    args=cli.parse_args()
    print(json.dumps(verify(args.project.resolve(),not args.graphs_only),indent=2))
