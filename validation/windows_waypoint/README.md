# Windows waypoint startup replay

Test-only tooling for OpenCPN PR #5558. It is kept on a validation branch of the
contributor's fork, not proposed as part of the production patch.

The workflow builds the exact public head using the project's Windows dependency
recipe and matching Release configuration, retains its executable/symbols, then
rebuilds the original three API functions. The test wrapper supplies the current
zlib library filename explicitly and includes the actual dependency DLL names;
these are build-environment adaptations, not production source changes. It verifies that removing exactly the three guard statements yields
the base's entire production translation unit. Both executable variants use the
same dependencies and configuration.

Historical Tactics 1.0.98 and its immediate `LateInit()` fix are built from pinned
revisions. The historical x86 import library is replaced with the tested core's
x64 import library. Two NMEA list node declarations and one window list node declaration use `auto` for wx 3.3
compatibility; traversal and plugin startup/timer code are unchanged. The exact
compatibility diff is included in the evidence.

Application binaries can be reused from run 46250238779. Every saved runtime and
application binary is checked against the recorded SHA-256 manifest before use.

Four isolated portable profiles exercise normal-speed original startup,
timing-controlled original startup, timing-controlled guarded startup and the
maintainer-fixed plugin on original core. CDB delays the first three startup
callbacks by 1.2 seconds. It observes actual plugin calls and returns without
changing application pointers or manually calling a callback.

Assertions require the appropriate plugin stack, observed manager pointers,
original access violation in the reported function, fixed startup finalization
and at least 25 seconds of survival after finalization. A debugger exit code of
zero is not sufficient. Logs, screenshots, source pins and hashes are artifacts.
Read the actual result artifact before declaring a test passed.

This uses a disposable GitHub-hosted Windows Server 2022 desktop VM with OpenGL
disabled. It does not establish behavior on Windows 10/11 client editions,
physical graphics hardware or a boat. No charts, navigation devices or personal
profiles are used. No release deployment or upstream pull request is created.
