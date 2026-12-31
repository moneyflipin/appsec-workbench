"""Architecture safeguards for the native portable release."""
import importlib.util
import io
from pathlib import Path
import struct
import tarfile
import tempfile
import unittest


PATH = Path(__file__).resolve().parents[1] / 'scripts/build_portable.py'
SPEC = importlib.util.spec_from_file_location('sast_build_portable', PATH)
BUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD)


def elf(machine):
    content = bytearray(64)
    content[:6] = b'\x7fELF\x02\x01'
    struct.pack_into('<H', content, 18, machine)
    return bytes(content)


class PackagingTests(unittest.TestCase):
    def archive(self, root, machine):
        path = root / 'rootfs.tar'
        with tarfile.open(path, 'w') as target:
            for name, content in (
                ('usr/bin/cppcheck', elf(machine)),
                ('usr/bin/busybox', elf(machine)),
                ('var/lib/dpkg/status', b'Package: cppcheck\nStatus: install ok installed\nVersion: 2.19.0\nArchitecture: amd64\n\n'),
            ):
                info = tarfile.TarInfo(name)
                info.size = len(content)
                target.addfile(info, io.BytesIO(content))
        return path

    def test_target_is_amd64(self):
        self.assertEqual(BUILD.TARGET, 'linux-amd64')
        self.assertEqual(BUILD.elf_machine(elf(62)), 62)
        self.assertEqual(BUILD.elf_machine(elf(183)), 183)
        with self.assertRaises(ValueError):
            BUILD.elf_machine(b'not ELF')

    def test_rootfs_metadata_rejects_arm64(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaisesRegex(ValueError, 'refuse to mislabel'):
                BUILD.rootfs_metadata(self.archive(root, 183), root)

    def test_rootfs_metadata_accepts_amd64(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            binary, packages = BUILD.rootfs_metadata(self.archive(root, 62), root)
            self.assertEqual(BUILD.elf_machine(binary.read_bytes()), 62)
            self.assertIn('cppcheck\t2.19.0\tamd64', packages)

    def test_footer_round_trip(self):
        raw = BUILD.FOOTER.pack(BUILD.MAGIC, 4096, 1024, 5120, 2048, b'0' * 32)
        self.assertEqual(len(raw), 80)
        self.assertEqual(BUILD.FOOTER.unpack(raw)[1:5], (4096, 1024, 5120, 2048))

    def test_rootfs_excludes_runtime_state(self):
        for name in ('home/user/.ssh/id_rsa', 'proc/kcore', 'var/log/app.log', 'usr/lib/llvm-21/include/header.h'):
            self.assertTrue(BUILD.excluded(tarfile.TarInfo(name)))
        self.assertFalse(BUILD.excluded(tarfile.TarInfo('usr/share/doc/cppcheck/copyright')))
        with self.assertRaises(ValueError):
            BUILD.excluded(tarfile.TarInfo('../outside'))


if __name__ == '__main__':
    unittest.main()
