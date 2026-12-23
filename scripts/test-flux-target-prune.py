"""Unit tests for superseded Cargo build-unit pruning in flux-target-cache.py."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'flux_target_cache', ROOT / 'actions/setup-rust/flux-target-cache.py'
)
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class PruneSupersededCargoUnitsTests(unittest.TestCase):
    def make_unit(self, base: Path, pkg: str, unit_hash: str, stems: list[str], mtime: float) -> Path:
        unit = base / 'debug' / 'build' / pkg / unit_hash
        fp = unit / 'fingerprint'
        out = unit / 'out'
        fp.mkdir(parents=True)
        out.mkdir(parents=True)
        (out / 'artifact.rlib').write_bytes(b'x' * 16)
        for stem in stems:
            f = fp / f'{stem}.json'
            f.write_text('{}')
            os.utime(f, (mtime, mtime))
        return unit

    def test_retains_two_newest_generations_per_package_and_stem(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'target'
            u1 = self.make_unit(target, 'marshal-daemon', '0000000000000001', ['lib-daemon'], 100.0)
            u2 = self.make_unit(target, 'marshal-daemon', '0000000000000002', ['lib-daemon'], 200.0)
            u3 = self.make_unit(target, 'marshal-daemon', '0000000000000003', ['lib-daemon'], 300.0)
            u4 = self.make_unit(target, 'marshal-daemon', '0000000000000004', ['lib-daemon'], 400.0)
            bin_u = self.make_unit(target, 'marshal-daemon', '0000000000000005', ['bin-daemon'], 50.0)

            removed = MOD.prune_superseded_cargo_units([str(target)])
            self.assertEqual(removed, 2)
            self.assertFalse(u1.exists())
            self.assertFalse(u2.exists())
            self.assertTrue(u3.exists())
            self.assertTrue(u4.exists())
            self.assertTrue(bin_u.exists())


if __name__ == '__main__':
    unittest.main()
