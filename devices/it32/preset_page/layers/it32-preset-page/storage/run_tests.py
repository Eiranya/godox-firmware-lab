"""Verify the frozen storage overlay on a standalone or merged iT32 image."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

sys.dont_write_bytecode = True
import test_storage
import storage_radio
import storage_transactions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', type=Path, default=test_storage.layer.CANDIDATE)
    parser.add_argument('--expect-sha256', help='also require this exact package digest')
    parser.add_argument('--suite', choices=('all', 'base', 'rollover', 'radio'), default='all')
    args = parser.parse_args()
    if not __debug__:
        parser.error('run without Python optimization so fixture assertions execute')
    image = args.image.read_bytes()
    digest = sha256(image).hexdigest()
    if args.expect_sha256 and args.expect_sha256.lower() != digest:
        parser.error(f'image digest mismatch: {digest}')
    print('image sha256', digest, args.image.resolve(), flush=True)
    print('storage payload sha256', sha256(test_storage.layer.manifest_sections()[0][2]).hexdigest(),
          flush=True)
    test_storage.image_check(image)
    if args.suite in ('base', 'all'):
        test_storage.masks_and_saves(image)
        test_storage.legacy_test(image)
        test_storage.field_quiet(image)
    if args.suite in ('rollover', 'all'):
        storage_transactions.run(image)
    if args.suite in ('radio', 'all'):
        storage_radio.run(image)
    print('PASS requested storage suite', args.suite, flush=True)


if __name__ == '__main__':
    main()
