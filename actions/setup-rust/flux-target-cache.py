"""Native Flux snapshots for the shared Linux workflow; remove targets after save."""
import json
import os
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile
import tomllib


def command(*args, capture=False):
    return subprocess.run(args, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


MAX_RETAINED_UNIT_GENERATIONS = 2


def _is_hex16(name):
    return len(name) == 16 and all(ch in '0123456789abcdefABCDEF' for ch in name)


def prune_superseded_cargo_units(paths, max_generations=MAX_RETAINED_UNIT_GENERATIONS):
    """Bound Cargo 1.100 build/<pkg>/<hash> unit directories per (profile, pkg, stems)
    so restored or saved ROSE snapshots cannot accumulate hundreds of historical hashes."""
    removed = 0
    for raw in paths:
        root = Path(raw)
        if not root.is_dir():
            continue
        # Match target/<profile>/build and target/<triple>/<profile>/build
        build_dirs = [p for p in root.glob('*/build') if p.is_dir()]
        build_dirs.extend(p for p in root.glob('*/*/build') if p.is_dir())
        for build_dir in build_dirs:
            for pkg_dir in build_dir.iterdir():
                if not pkg_dir.is_dir():
                    continue
                groups = {}
                for unit_dir in pkg_dir.iterdir():
                    if not unit_dir.is_dir() or not _is_hex16(unit_dir.name):
                        continue
                    fp_dir = unit_dir / 'fingerprint'
                    if not fp_dir.is_dir():
                        continue
                    stems = []
                    newest = 0.0
                    for fp_file in fp_dir.iterdir():
                        if fp_file.suffix == '.json' and fp_file.is_file():
                            stems.append(fp_file.stem)
                            try:
                                newest = max(newest, fp_file.stat().st_mtime)
                            except OSError:
                                pass
                    if not stems:
                        continue
                    key = tuple(sorted(stems))
                    groups.setdefault(key, []).append((newest, unit_dir.name, unit_dir))
                for entries in groups.values():
                    if len(entries) <= max_generations:
                        continue
                    entries.sort(key=lambda item: (item[0], item[1]), reverse=True)
                    for _, _, stale_dir in entries[max_generations:]:
                        shutil.rmtree(stale_dir, ignore_errors=True)
                        removed += 1
    if removed:
        print(f'Pruned {removed} superseded Cargo build unit directorie(s) from ROSE snapshot')
    return removed


def restore():
    plugin = os.environ.get('FLUX_CACHE_PLUGIN', '').strip()
    plugin_options = [line.strip() for line in os.environ.get('FLUX_CACHE_PLUGIN_OPTIONS', '').splitlines() if line.strip()]
    if plugin_options and not plugin:
        raise ValueError('Snapshot plugin options require a plugin')
    root = Path(os.environ['GITHUB_WORKSPACE']).resolve()
    config = tomllib.loads((root / 'flux.toml').read_text())
    if not config.get('cache', {}).get('s3'):
        raise ValueError('S3 workflow requires [cache.s3] in flux.toml; see setup-rust documentation')
    flux = os.environ['CARGO_FLUX_BIN']
    metadata = json.loads(command('cargo', 'metadata', '--no-deps', '--format-version', '1', capture=True))
    paths = []
    for value in [metadata['target_directory'], metadata.get('build_directory') or metadata['target_directory']]:
        relative = Path(value).resolve().relative_to(root)
        if relative == Path('.'):
            raise ValueError('Cargo target must not be the source checkout')
        if str(relative) not in paths:
            paths.append(str(relative))
    event = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text())
    repo = os.environ['GITHUB_REPOSITORY']
    ref = os.environ['GITHUB_REF']
    default_ref = 'refs/heads/' + event['repository']['default_branch']
    scope = os.environ.get('FLUX_CACHE_SCOPE', '')
    suffix = ':' + scope if scope else ''
    key = command(flux, 'storage', 'cargo-key', '--scope', f'{repo}:{ref}{suffix}', capture=True).strip()
    fallback = command(flux, 'storage', 'cargo-key', '--scope', f'{repo}:{default_ref}{suffix}', capture=True).strip()
    path_args = [arg for p in paths for arg in ['--path', p]]
    command(flux, 'storage', 'restore', '--key', key, '--key', fallback, *path_args)
    for p in paths:
        command(flux, 'storage', 'sources', '--restore', '--path', p)
    if plugin == 'cargo':
        prune_superseded_cargo_units(paths)
    writable = os.environ.get('GITHUB_EVENT_NAME') != 'pull_request_target' and (
        'pull_request' not in event or event['pull_request']['head']['repo']['full_name'] == repo)
    state = {'paths': paths, 'key': key, 'writable': writable,
             'plugin': plugin, 'plugin_options': plugin_options}
    with tempfile.NamedTemporaryFile(mode='w', dir=os.environ['RUNNER_TEMP'], suffix='.flux-cache.json', delete=False) as f:
        json.dump(state, f)
        state_file = f.name
    with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
        f.write(f'state={state_file}\n')


def save():
    state_file = Path(os.environ['FLUX_CACHE_STATE'])
    state = json.loads(state_file.read_text())
    if not state['writable']:
        print('Read-only cache job: retaining local targets')
        return
    flux = os.environ['CARGO_FLUX_BIN']
    paths = [p for p in state['paths'] if Path(p).exists()]
    if paths:
        if state.get('plugin') == 'cargo':
            prune_superseded_cargo_units(paths)
        for p in paths:
            command(flux, 'storage', 'sources', '--path', p)
        plugin_args = ['--plugin', state['plugin']] if state.get('plugin') else []
        plugin_args.extend(arg for option in state.get('plugin_options', []) for arg in ['--plugin-option', option])
        command(flux, 'storage', 'save', *plugin_args, '--key', state['key'],
                *[arg for p in paths for arg in ['--path', p]])
        root = Path(os.environ['GITHUB_WORKSPACE']).resolve()
        targets = [Path(p) for p in paths]
        for target in targets:
            resolved = target.resolve()
            if target.is_symlink() or resolved == root or not resolved.is_relative_to(root):
                raise ValueError('Refusing to clean a target outside this checkout')
        for target in targets:
            shutil.rmtree(target)
            print(f'Removed uploaded local Cargo target: {target}')
    state_file.unlink()


if __name__ == '__main__':
    {'restore': restore, 'save': save}[sys.argv[1]]()
