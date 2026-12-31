#!/usr/bin/env python3
"""Build the self-contained Linux x86_64/AMD64 executable.

Native AMD64: --container with an analyzer image from packaging/Dockerfile.
Cross-build: --rootfs-tar exported from AMD64 + --compiler x86_64-linux-gnu-gcc.
No Docker, Python or installed analyzers are required by the resulting file.
"""

import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import shutil
import struct
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sast_project import __version__

MAGIC = b'SAST_BUNDLE_V1'
FOOTER = struct.Struct('<16sQQQQ32s')
TARGET = 'linux-amd64'
ELF_MACHINE = 62


def file_hash(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def elf_machine(data):
    if len(data) < 20 or data[:6] != b'\x7fELF\x02\x01':
        raise ValueError('Expected a 64-bit little-endian ELF executable')
    return struct.unpack_from('<H', data, 18)[0]


def application_files():
    files = {f'opt/sast/sast_project/{p.name}': p for p in (ROOT / 'sast_project').glob('*.py')}
    files['opt/sast/portable_entry.py'] = ROOT / 'packaging/portable_entry.py'
    files['opt/sast/README.md'] = ROOT / 'README.md'
    for path in (ROOT / 'examples/demo').rglob('*'):
        if path.is_file() and (path.suffix == '.c' or path.name == 'Makefile'):
            files['opt/sast/examples/demo/' + path.relative_to(ROOT / 'examples/demo').as_posix()] = path
    return files


def excluded(member):
    path = PurePosixPath(member.name)
    if path.is_absolute() or '..' in path.parts:
        raise ValueError(f'Unsafe rootfs entry: {member.name}')
    name = path.as_posix().removeprefix('./')
    skip = ('dev', 'proc', 'sys', 'tmp', 'run', 'project', 'root', 'home', 'boot',
            'var/cache', 'var/lib/apt/lists', 'var/lib/cloud', 'var/log', 'etc/ssh',
            'usr/share/man', 'usr/share/info', 'usr/lib/modules', 'usr/lib/firmware', 'usr/src')
    parts = path.parts
    llvm_headers = len(parts) > 3 and parts[0] == 'usr' and parts[1] == 'lib' and parts[2].startswith('llvm-') and parts[3] in ('include', 'build')
    return member.isdev() or llvm_headers or any(name == p or name.startswith(p + '/') for p in skip) or '__pycache__' in path.parts or name == '.dockerenv'


def add_bytes(target, name, data, mode=0o644):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = mode
    target.addfile(info, io.BytesIO(data))


def rootfs_metadata(archive, work):
    packages = ''
    busybox = work / 'busybox-amd64'
    machines = {}
    with tarfile.open(archive, 'r:*') as source:
        for member in source:
            name = PurePosixPath(member.name).as_posix().removeprefix('./')
            if name not in ('usr/bin/busybox', 'bin/busybox', 'usr/bin/cppcheck', 'var/lib/dpkg/status') or not member.isfile():
                continue
            stream = source.extractfile(member)
            with stream:
                if name == 'var/lib/dpkg/status':
                    packages = stream.read().decode('utf-8')
                elif name.endswith('/busybox'):
                    with busybox.open('wb') as output:
                        shutil.copyfileobj(stream, output)
                    machines['busybox'] = elf_machine(busybox.read_bytes()[:20])
                else:
                    machines['cppcheck'] = elf_machine(stream.read(20))
    if machines != {'busybox': ELF_MACHINE, 'cppcheck': ELF_MACHINE}:
        raise ValueError(f'Expected AMD64 BusyBox and Cppcheck, found {machines}; refuse to mislabel an ARM64 bundle')
    if not packages:
        raise ValueError('Missing package manifest in rootfs')
    selected = []
    for paragraph in packages.split('\n\n'):
        fields = dict(line.split(': ', 1) for line in paragraph.splitlines() if ': ' in line and not line.startswith(' '))
        if fields.get('Status') == 'install ok installed':
            selected.append(f"{fields.get('Package')}\t{fields.get('Version')}\t{fields.get('Architecture')}")
    return busybox, sorted(selected)


def rootfs_archive(source_path, path, files, manifest):
    print('Compressing AMD64 toolchain...', flush=True)
    temporary = path.with_suffix('.partial')
    try:
        with temporary.open('wb') as raw, gzip.GzipFile(filename='', mode='wb', fileobj=raw, compresslevel=6, mtime=0) as zipped:
            with tarfile.open(fileobj=zipped, mode='w|', format=tarfile.PAX_FORMAT) as target, tarfile.open(source_path, mode='r|*') as source:
                count = 0
                for member in source:
                    if excluded(member):
                        continue
                    stream = source.extractfile(member) if member.isfile() else None
                    member.uid = member.gid = 0
                    member.uname = member.gname = ''
                    member.mtime = 0
                    member.mode &= ~0o6000
                    member.pax_headers = {}
                    if stream is None:
                        target.addfile(member)
                    else:
                        with stream:
                            target.addfile(member, stream)
                    count += 1
                for directory in ('dev', 'proc', 'sys', 'tmp', 'run', 'root', 'home', 'mnt', 'media', 'host', 'opt/sast'):
                    info = tarfile.TarInfo(directory)
                    info.type = tarfile.DIRTYPE
                    info.mode = 0o1777 if directory == 'tmp' else 0o755
                    target.addfile(info)
                for name, file in sorted(files.items()):
                    add_bytes(target, name, file.read_bytes())
                add_bytes(target, 'opt/sast/bundle-manifest.json', json.dumps(manifest, indent=2).encode())
        temporary.replace(path)
        print(f'Packed {count} entries / {path.stat().st_size / 1048576:.1f} MiB', flush=True)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def build(container, output, work, rootfs_tar=None, compiler='gcc'):
    work.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    if rootfs_tar is None:
        details = json.loads(subprocess.check_output(['docker', 'inspect', container], text=True))[0]
        image = json.loads(subprocess.check_output(['docker', 'image', 'inspect', details['Image']], text=True))[0]
        if image['Architecture'] != 'amd64':
            raise ValueError(f"Container {container} is {image['Architecture']}, not AMD64")
        rootfs_tar = work / 'amd64-export.tar'
        with rootfs_tar.open('wb') as destination:
            subprocess.run(['docker', 'export', container], stdout=destination, check=True)
    print('Verifying AMD64 rootfs...', flush=True)
    busybox, packages = rootfs_metadata(rootfs_tar, work)
    files = application_files()
    root_hash = file_hash(rootfs_tar)
    fingerprint = hashlib.sha256(root_hash.encode())
    fingerprint.update(Path(__file__).read_bytes())
    for name, file in sorted(files.items()):
        fingerprint.update(name.encode())
        fingerprint.update(file.read_bytes())
    manifest = {'application': 'SAST Sentinel', 'version': __version__, 'platform': TARGET,
                'elf_machine': ELF_MACHINE, 'rootfs_source_sha256': root_hash, 'packages': packages,
                'content_fingerprint': fingerprint.hexdigest(),
                'components': ['Python', 'Cppcheck', 'Clang Static Analyzer', 'GCC/G++', 'make', 'autotools', 'PRoot', 'BusyBox'],
                'runtime': 'Unprivileged native AMD64 launcher; rootfs cached after first launch; no Docker at runtime.'}
    archive = work / f'amd64-rootfs-{fingerprint.hexdigest()[:16]}.tar.gz'
    if not archive.exists():
        rootfs_archive(rootfs_tar, archive, files, manifest)
    else:
        print(f'Reusing {archive.name}', flush=True)
    launcher = work / 'launcher-amd64'
    subprocess.run([compiler, '-static', '-O2', '-s', '-Wall', '-Wextra', '-Werror',
                    f'-DSAST_VERSION="{__version__}"', f'-DSAST_ARCH="{TARGET}"',
                    str(ROOT / 'packaging/portable-launcher.c'), '-o', str(launcher)], check=True)
    if elf_machine(launcher.read_bytes()[:20]) != ELF_MACHINE:
        raise ValueError('Compiler produced a non-AMD64 launcher; use --compiler x86_64-linux-gnu-gcc')
    digest = bytes.fromhex(file_hash(archive))
    temporary = output.with_suffix(output.suffix + '.partial')
    try:
        with temporary.open('wb') as bundle:
            for file in (launcher, busybox, archive):
                if file == busybox:
                    busy_offset = bundle.tell()
                if file == archive:
                    root_offset = bundle.tell()
                with file.open('rb') as source:
                    shutil.copyfileobj(source, bundle)
            bundle.write(FOOTER.pack(MAGIC, busy_offset, root_offset - busy_offset, root_offset, archive.stat().st_size, digest))
        temporary.chmod(0o755)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    output.with_suffix(output.suffix + '.sha256').write_text(f'{file_hash(output)}  {output.name}\n')
    output.with_suffix(output.suffix + '.manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(f'Built AMD64: {output} ({output.stat().st_size / 1048576:.1f} MiB)', flush=True)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--container', default='sast-project-amd64')
    parser.add_argument('--rootfs-tar', type=Path, help='AMD64 rootfs tar for a cross-build')
    parser.add_argument('--compiler', default='gcc', help='Native gcc or cross compiler x86_64-linux-gnu-gcc')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist/sast-sentinel')
    parser.add_argument('--work-dir', type=Path, default=ROOT / '.work/portable-build-amd64')
    args = parser.parse_args()
    try:
        build(args.container, args.output.resolve(), args.work_dir.resolve(), args.rootfs_tar.resolve() if args.rootfs_tar else None, args.compiler)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(2, f'Build failed: {exc}\n')


if __name__ == '__main__':
    main()
