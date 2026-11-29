"""Observe real Windows startup under CDB; never infer success from debugger exit code."""
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import time

ROOT = Path.cwd()
EVIDENCE = ROOT/'evidence'
CDB = Path(r'C:\Program Files (x86)\Windows Kits\10\Debuggers\x64\cdb.exe')
assert CDB.exists(), f'CDB unavailable: {CDB}'
runtime = ROOT/'core/build/test/Release'
assert (runtime/'opencpn.exe').exists(), runtime

conf = '''[Settings]
NavMessageShown=1
ConfigVersionString=Version 5.15.0-0+7af05dc Build 2026-11-16
OpenGL=0
[Canvas]
CanvasConfig=0
[Canvas/CanvasConfig1]
canvasVPLatLon="50.8, -1.1"
canvasVPScale=0.002
[PlugIns/tactics_pi.dll]
bEnabled=1
[PlugIns/Tactics]
Version=2
TacticsCount=1
[PlugIns/Tactics/Tactics1]
Name=startup-test
Caption=Tactics startup test
Orientation=V
Persistence=1
InstrumentCount=2
Instrument1=41
Instrument2=46
'''

results = []
for label, core, plugin, delay in [
    ('before-normal', 'before', 'old', False),
    ('before-slow', 'before', 'old', True),
    ('fixed-slow', 'guarded', 'old', True),
    ('lateinit-slow', 'before', 'lateinit', True),
]:
    stage = Path(r'C:\ocpn5558')/label
    shutil.copytree(runtime, stage)
    for name in ['opencpn.exe', 'opencpn.pdb']:
        shutil.copy2(ROOT/'binaries'/core/name, stage/name)
    pd = ROOT/'binaries'/f'tactics-{plugin}'
    (stage/'plugins').mkdir(exist_ok=True)
    for name in ['tactics_pi.dll', 'tactics_pi.pdb']:
        if (pd/name).exists(): shutil.copy2(pd/name, stage/'plugins'/name)
    shutil.copytree(pd/'data', stage/'plugins/tactics_pi/data', dirs_exist_ok=True)
    (stage/'opencpn.conf').write_text(conf)
    (stage/'initial.conf').write_text(conf)
    (stage/'returned.txt').write_text('.printf "PROBE_RETURN value=%d\\n", @al\ngc\n')
    (stage/'lookup.txt').write_text(
        '.if (@$t1 < 3) { .printf "PROBE_LOOKUP manager=%p output=%p\\n", poi(opencpn!pWayPointMan), @rdx; '
        'k 8; bp /1 poi(@rsp) "$$><'+str(stage/'returned.txt')+'"; r @$t1 = @$t1+1; }\ngc\n')
    pause = '.sleep 0n1200;' if delay else ''
    (stage/'startup.txt').write_text(
        '.if (@$t0 < 3) { .printf "PROBE_INIT manager=%p\\n", poi(opencpn!pWayPointMan); '
        +pause+' r @$t0 = @$t0+1; }\ngc\n')
    commands = (
        '.sympath '+str(stage)+';'+str(stage/'plugins')+'\n.reload /f opencpn.exe\n'
        'r @$t0 = 0\nr @$t1 = 0\n'
        'sxe -c ".echo VALIDATION_ACCESS_VIOLATION; .exr -1; k 16; q" av\n'
        'bu opencpn!MyFrame::OnInitTimer "$$><'+str(stage/'startup.txt')+'"\n'
        'bu opencpn!GetSingleWaypoint "$$><'+str(stage/'lookup.txt')+'"\n'
        '.printf "PROBE_PID %d\\n", @$tpid\ng\n')
    (stage/'commands.txt').write_text(commands)
    started = time.monotonic()
    with (stage/'debugger.log').open('w') as out:
        p = subprocess.Popen([str(CDB), '-cf', str(stage/'commands.txt'),
                              str(stage/'opencpn.exe'), '-p', '-G', '-c', str(stage)],
                             cwd=stage, stdout=out, stderr=subprocess.STDOUT)
        finalized_at = None
        while p.poll() is None and time.monotonic()-started < 80:
            logs = list(stage.glob('opencpn.log'))
            text = logs[0].read_text(errors='replace') if logs else ''
            if 'OnInitTimer...Finalize Canvases' in text and finalized_at is None:
                finalized_at = time.monotonic()
            if finalized_at and time.monotonic()-finalized_at >= 25:
                break
            time.sleep(.5)
        alive = p.poll() is None
        observed = 0 if finalized_at is None else time.monotonic()-finalized_at
        forced_termination = False
        if alive:
            subprocess.run(['powershell', '-NoProfile', '-Command',
                'Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; '
                '$r=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds; '
                '$b=New-Object Drawing.Bitmap($r.Width,$r.Height); $g=[Drawing.Graphics]::FromImage($b); '
                '$g.CopyFromScreen($r.Location,[Drawing.Point]::Empty,$r.Size); '
                f"$b.Save('{stage}/desktop.png'); $g.Dispose(); $b.Dispose(); "
                '(Get-Process opencpn -ErrorAction SilentlyContinue).CloseMainWindow()'], check=False)
            try: p.wait(timeout=15)
            except subprocess.TimeoutExpired:
                forced_termination = True
                subprocess.run(['taskkill', '/PID', str(p.pid), '/T', '/F'], check=False)
                p.wait(timeout=10)
    debug = (stage/'debugger.log').read_text(errors='replace')
    app = (stage/'opencpn.log').read_text(errors='replace') if (stage/'opencpn.log').exists() else ''
    lookups = re.findall(r'PROBE_LOOKUP manager=([0-9a-fA-F`]+) output=([0-9a-fA-F`]+)', debug)
    # -cf echoes the command which installs this handler. Only its separately
    # emitted line establishes an exception; matching the command text would
    # incorrectly label every successful run as a crash.
    crash = bool(re.search(r'^VALIDATION_ACCESS_VIOLATION\s*$', debug, re.MULTILINE))
    completed = 'OnInitTimer...Finalize Canvases' in app
    result = {'case':label,'delay':delay,'core':core,'plugin':plugin,'access_violation':crash,
              'startup_completed':completed,'alive_at_end_of_observation':alive,
              'observed_seconds_after_startup':observed,'forced_termination':forced_termination,
              'lookups':lookups,'false_returns':debug.count('PROBE_RETURN value=0'),
              'debugger_exit_code':p.returncode}
    dest = EVIDENCE/label
    dest.mkdir(parents=True, exist_ok=True)
    for item in stage.iterdir():
        if item.suffix in ['.log','.txt','.ini','.conf','.png'] and item.is_file():
            shutil.copy2(item,dest/item.name)
    (dest/'result.json').write_text(json.dumps(result, indent=2))
    results.append(result)
    print(json.dumps(result), flush=True)
    shutil.rmtree(stage)

(EVIDENCE/'results.json').write_text(json.dumps(results, indent=2))
for result in results:
    name = result['case']
    debug = (EVIDENCE/name/'debugger.log').read_text(errors='replace')
    assert result['lookups'], (name, 'No observed real plugin lookup')
    assert 'tactics_pi!' in debug, (name, 'No plugin stack')
    nulls = [int(manager.replace('`',''),16)==0 for manager,output in result['lookups']]
    # Windows may reproduce even without the explicit pauses. Accept that only
    # when the observed failure is the same null-manager/plugin call chain.
    if name == 'before-slow' or (name == 'before-normal' and result['access_violation']):
        assert result['access_violation'] and nulls[0], result
        assert 'FindRoutePointByGUID' in debug, 'Crash is not the reported null-manager path'
    else:
        assert not result['access_violation'] and result['startup_completed'], result
        assert result['alive_at_end_of_observation'], result
        assert result['observed_seconds_after_startup'] >= 25, result
        assert result['false_returns'] >= 1, result
        if name == 'fixed-slow': assert any(nulls), 'Timing test did not reach early call'
        else: assert not any(nulls), 'Control unexpectedly called before manager initialization'
print('All four native Windows startup scenarios verified.')
