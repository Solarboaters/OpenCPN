"""Prepare exact-source Windows executables and historical real Tactics plugins."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import os

ROOT = Path.cwd()
CORE = ROOT / 'core'
OUT = ROOT / 'binaries'
EVIDENCE = ROOT / 'evidence'
EVIDENCE.mkdir(exist_ok=True)

def run(*args, cwd=ROOT):
    print('RUN', list(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), cwd=cwd, check=True)

def git(*args):
    return subprocess.check_output(['git', '-C', str(CORE), *args])

head = '7af05dcaef1d6cf0d3bdc525a00c9cae001ff981'
base = '3455e4aeb2e7ec40bfc5b46157089a783f97348d'
assert git('rev-parse', 'HEAD').decode().strip() == head
source = 'gui/src/ocpn_plugin_gui.cpp'
before, after = git('show', f'{base}:{source}'), git('show', f'{head}:{source}')
guard = b'  if (!pWayPointMan || !pwaypoint) return false;\n\n'
assert after.count(guard) == 3 and after.replace(guard, b'') == before
assert (CORE/source).read_bytes().replace(b'\r\n', b'\n') == after
prepared = os.environ.get('PREBUILT_CORE_RUN')
if prepared:
    assert prepared == '46250238779'
    expected = json.loads((Path(__file__).parent/'prepared-core-sha256.json').read_text())
    for name, digest in expected.items():
        with (ROOT/name).open('rb') as stream:
            assert hashlib.file_digest(stream, 'sha256').hexdigest() == digest, name
    print('Verified saved original and guarded builds from run', prepared, flush=True)
else:
    (CORE/source).write_bytes(before)
    run('cmake', '--build', CORE/'build', '--config', 'Release', '--target', 'opencpn')
    (OUT/'before').mkdir(parents=True, exist_ok=True)
    for name in ['opencpn.exe', 'opencpn.pdb', 'opencpn.lib']:
        shutil.copy2(CORE/'build/Release'/name, OUT/'before'/name)
    (CORE/source).write_bytes(after)
    assert not git('diff', '--name-only').strip(), 'Production source not restored'

# Reuse the successful symbol-enabled plugin build while iterating the observer.
prepared_plugins = os.environ.get('PREBUILT_PLUGIN_RUN')
if prepared_plugins:
    assert prepared_plugins == '46261148499'
    saved = ROOT/'prepared-plugins'
    manifest = json.loads((saved/'evidence/manifest.json').read_text())
    assert manifest['core_head'] == head and manifest['core_base'] == base
    assert manifest['plugins'] == {
        'old': '1c9f0e1c9d400d27c4dba64ea6bcc3900a35b019',
        'lateinit': 'c0edc4a5486c1148b7fd670c962526384d0448e4'}
    for label in ['old', 'lateinit']:
        source_dir = saved/'binaries'/f'tactics-{label}'
        for filename in ['tactics_pi.dll', 'tactics_pi.pdb']:
            name = f'tactics-{label}\\{filename}'
            digest = manifest['sha256'][name]
            with (source_dir/filename).open('rb') as stream:
                assert hashlib.file_digest(stream, 'sha256').hexdigest() == digest
        shutil.copytree(source_dir, OUT/f'tactics-{label}', dirs_exist_ok=True)
    manifest['prepared_plugin_run'] = prepared_plugins
    (EVIDENCE/'manifest.json').write_text(json.dumps(manifest, indent=2))
    for file in (saved/'evidence').glob('*.diff'):
        shutil.copy2(file, EVIDENCE/file.name)
    print('Verified saved symbol-enabled plugins from run', prepared_plugins, flush=True)
    raise SystemExit(0)

plugin = ROOT/'tactics'
run('git', 'clone', '--no-checkout', 'https://github.com/rgleason/tactics_pi.git', plugin)
wx = CORE/'cache/wxWidgets-3.3.4'
os.environ['PATH'] += ';' + ';'.join(str(x) for x in [
    Path(r'C:\Program Files\Poedit\Gettexttools\bin'),
    Path(r'C:\Program Files (x86)\Poedit\Gettexttools\bin'),
    CORE/'cache/buildwin', wx/'lib/vc14x_x64_dll'])
revisions = {'old': '1c9f0e1c9d400d27c4dba64ea6bcc3900a35b019',
             'lateinit': 'c0edc4a5486c1148b7fd670c962526384d0448e4'}
for label, revision in revisions.items():
    run('git', 'checkout', '--detach', revision, cwd=plugin)
    run('git', 'submodule', 'update', '--init', '--depth', '1', cwd=plugin)
    # wx 3.3 uses compatibility iterators instead of the old generated node
    # type. Infer precisely the return type without changing traversal logic.
    nmea = plugin/'opencpn-libs/nmea0183/src/nmea0183.cpp'
    text = nmea.read_text()
    old = 'wxMRLNode *node = response_table.GetFirst();'
    new = 'auto node = response_table.GetFirst();'
    if text.count(old) == 2:
        nmea.write_text(text.replace(old, new))
    else:
        assert text.count(new) == 2 and old not in text
    compatibility_diff = subprocess.check_output([
        'git', '-C', str(plugin/'opencpn-libs'), 'diff', '--', 'nmea0183/src/nmea0183.cpp'])
    (EVIDENCE/'plugin-wx33-compatibility.diff').write_bytes(compatibility_diff)
    window_source = plugin/'src/tactics_pi.cpp'
    original_window_source = window_source.read_bytes()
    window_text = window_source.read_text()
    old_window = 'wxWindowListNode* node = GetChildren().GetFirst();'
    assert window_text.count(old_window) == 1
    window_source.write_text(window_text.replace(old_window, 'auto node = GetChildren().GetFirst();'))
    window_diff = subprocess.check_output([
        'git', '-C', str(plugin), 'diff', '--', 'src/tactics_pi.cpp'])
    (EVIDENCE/f'plugin-{label}-window-compatibility.diff').write_bytes(window_diff)
    # The historical project carries a 32-bit import library. Bind its unchanged
    # API header to the exact x64 application being tested instead.
    shutil.copy2(OUT/'guarded/opencpn.lib', plugin/'opencpn-libs/api-18/msvc-wx32/opencpn.lib')
    build = ROOT/'tactics-build'
    run('cmake', '-S', plugin, '-B', build, '-A', 'x64', '-G', 'Visual Studio 17 2022',
        '-DUSE_GL=OFF', '-DCMAKE_BUILD_TYPE=Release',
        '-DCMAKE_CXX_FLAGS_RELEASE=/MD /O2 /Ob2 /DNDEBUG /Zi',
        '-DCMAKE_SHARED_LINKER_FLAGS_RELEASE=/DEBUG /INCREMENTAL:NO', '-DCMAKE_POLICY_VERSION_MINIMUM=3.5',
        f'-DwxWidgets_ROOT_DIR={wx}', f'-DwxWidgets_LIB_DIR={wx}/lib/vc14x_x64_dll',
        '-DwxWidgets_CONFIGURATION=mswu')
    run('cmake', '--build', build, '--config', 'Release', '--target', 'tactics_pi')
    target = OUT/f'tactics-{label}'
    target.mkdir(parents=True, exist_ok=True)
    dlls = list(build.rglob('tactics_pi.dll'))
    assert len(dlls) == 1, dlls
    shutil.copy2(dlls[0], target/'tactics_pi.dll')
    pdbs = list(build.rglob('tactics_pi.pdb'))
    assert len(pdbs) == 1, pdbs
    shutil.copy2(pdbs[0], target/'tactics_pi.pdb')
    shutil.copytree(plugin/'data', target/'data', dirs_exist_ok=True)
    window_source.write_bytes(original_window_source)

manifest = {'core_head': head, 'core_base': base, 'plugins': revisions,
            'prepared_core_run': prepared,
            'binding_note': 'Historical plugin import library replaced with tested x64 core import library. Two NMEA list and one window list node declarations use auto for wx3.3 compatibility; startup and timer source unchanged.',
            'sha256': {}}
for file in OUT.rglob('*'):
    if file.is_file() and file.suffix.lower() in ['.exe', '.dll', '.pdb', '.lib']:
        with file.open('rb') as stream:
            manifest['sha256'][str(file.relative_to(OUT))] = hashlib.file_digest(stream, 'sha256').hexdigest()
(EVIDENCE/'manifest.json').write_text(json.dumps(manifest, indent=2))
