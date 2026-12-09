from pathlib import Path
from hashlib import sha256

START = 0x080a8c58 - 0x0800c000
LENGTH = 134

def apply(image):
    blob = Path(__file__).with_name('multiplier.bin').read_bytes()
    if sha256(image[START:START+LENGTH]).hexdigest() != 'd135f7f70e827fae678ff12e03022a1bb6ab2a791f4f74373e45c8a3746f11eb':
        raise ValueError('unexpected screen timeout function')
    if sha256(blob).hexdigest() != '22b41b257a557f664a073df13a28fb90938722fa1748c3ee478d1c8698dd8ae8':
        raise ValueError('unexpected display overlay')
    image[START:START+LENGTH] = blob.ljust(LENGTH, b'\xff')
