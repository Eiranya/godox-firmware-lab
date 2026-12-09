"""Integrate three independently built images over the same complete ordinary iT32 package."""
from argparse import ArgumentParser
from hashlib import md5, sha256
import json
from pathlib import Path
from build_gesture import APP, BASE, BODY, PIN, ROOT, apply, valid
import sys
sys.path.insert(0, str(ROOT / "it32-model-frame"))
from overlay import apply as frame_apply


def merge(radio, output):
    if output.resolve() in {f.resolve() for f in (BASE, radio)}:
        raise ValueError('choose a distinct output')
    base = BASE.read_bytes()
    if sha256(base).hexdigest() != PIN or not valid(base):
        raise ValueError('unexpected integration base')
    merged = bytearray(base)
    summary = {'base': PIN, 'layers': {}}
    for name, im in [('gesture', apply(base)), ('radio', radio.read_bytes()), ('frame', frame_apply(base))]:
        if not valid(im) or im[0xa0000:BODY] != base[0xa0000:BODY] or im[BODY+16:] != base[BODY+16:]:
            raise ValueError(f'incompatible {name} image')
        changed = [i for i in range(0xa0000) if base[i] != im[i]]
        if not changed:
            raise ValueError(f'empty {name} layer')
        for i in changed:
            if merged[i] != base[i]:
                raise ValueError(f'overlap at {APP+i:#010x}')
            merged[i] = im[i]
        summary['layers'][name] = {'sha256': sha256(im).hexdigest(), 'changed_app_bytes': len(changed)}
    merged[BODY:BODY+16] = md5(memoryview(merged)[:BODY]).digest()
    if merged != frame_apply(apply(radio.read_bytes())):
        raise ValueError('full layer preimage check disagrees with independent merge')
    summary.update(sha256=sha256(merged).hexdigest(), bytes=len(merged), body_md5=merged[BODY:BODY+16].hex())
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(merged)
    output.with_name('sha256.json').write_text(json.dumps(summary, indent=2)+'\n')
    print(summary['sha256'], output)


if __name__ == '__main__':
    p = ArgumentParser(description=__doc__)
    for arg in ('radio', 'output'):
        p.add_argument(arg, type=Path)
    a = p.parse_args()
    merge(a.radio, a.output)
