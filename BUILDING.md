## Automatic build and test housekeeping

Use `build.bat` (Windows) or `scripts/build_linux.sh` (Linux). These runners build
in `.qa/managed`, read back the generated archive and verify every file against
the expansion, then promote the usual `dist/` output. They keep one current
expanded build/package and one previous verified archive per edition/platform
under `dist/.previous/`. Successful intermediate output is removed automatically.
The archive check verifies packaging integrity, not runtime/release acceptance;
normal qualification and publication proofs are still required.

Direct `python -m pytest` now owns a unique project-local temporary directory and
removes it after a successful session. `python tools/run_tests.py -- <test paths>`
also captures command output and JUnit. For packaged diagnostics use
`python tools/run_tests.py --headless <absolute exe> --mode immediate`.
Result JSON is preserved before successful diagnostic payloads are removed.
Explicit external `--basetemp` and xdist worker directories remain caller-owned.

The newest two failed payloads and latest 20 compact reports per scenario remain;
command logs retain at most their last 8 MiB. Cleanup retries on subsequent runs.
Use runner `--keep "reason"` only for a fixture needed for follow-up work. Pins,
unclosed runs and their leases are protected and require deliberate retirement.
No historical `.qa`, external TEMP, shared dependency, save or installed client
is adopted for automatic deletion. Links and their targets are not traversed;
protected link skeletons or open files are reported for review. Changed/unowned
`dist` output is preserved and blocks replacement. A stale build lock is never
silently stolen: inspect its PID and unfinished run before retiring it.

Do not invoke PyInstaller directly for routine builds: that bypasses retention.
Frozen release scripts stay historical; new release drivers must use the managed
runner and keep their qualification/publication receipts outside its payload.

## Linux client HTTPS

The Linux x86-64 build needs a C compiler (`cc`) and glibc development headers.
`build_linux.spec` compiles `src/core/client/proton_cdn.c` into the launcher's
`_internal/runtime/cdn` folder. For a source checkout, run
`python3 -m src.core.proton_cdn` after changing the C source and before
launching a build 3724492 client on port 8443. Packaged players need no compiler.

The launcher sets the library environment only for the selected Proton session.
The adapter routes local TCP requests for 127.0.0.1 port 443 to the verified
8443 endpoint. EVE still performs TLS negotiation and certificate validation.
It requires no extra listener, root privileges or changes to the save.

## Linux client data reader

Before running `scripts/build_linux.sh`, place the unmodified [Python 3.10.11 Windows x64 embeddable distribution](https://www.python.org/ftp/python/3.10.11/python-3.10.11-embed-amd64.zip) in `.qa/runtime/python-3.10.11-embed-amd64.zip` at the source root. The build checks SHA-256 `608619f8619075629c9c69f361352a0da6ed7e62f83a0e19c63e0ea32eb7629d` and ships the complete archive with its license. A missing or changed archive blocks the build.

Linux uses the player's Proton installation to run the EveJS server's data reader with this runtime in a temporary prefix. No external Linux setup package is required. Native server dependencies, game data and Docker images are separate inputs. Keep the launcher build and client records out of the game resource cache.

## Windows build inputs

Use Windows x64, CPython 3.12.14 and requirements-build.txt. The recorded builder
used PyInstaller 6.21.0. In a fresh environment, install requirements-build.txt:

    build.bat

Distribute the entire EveJS-Launcher-V1 folder: its executable and `_internal`.
The build does not launch the application. Test against isolated settings.
SOURCE-MANIFEST.json records source/build inputs and the packaged EXE hash;
it does not promise reproducible EXE bytes across toolchains. See
RELEASE-VALIDATION.md for release validation.

## Isolated startup and close checks

The source entry point and packaged executable accept an explicit diagnostic:

```powershell
.\EveJS-Launcher-V1.exe --headless-check C:\Launcher-QA --check-mode immediate
```

Use an absolute writable directory without junctions or symlinks. Each invocation
creates a fresh `run-<id>` subdirectory with private APPDATA, LOCALAPPDATA, temporary
files and empty synthetic installation roots. Automatic updates, audio and service
startup are disabled. The diagnostic uses Qt's offscreen platform and never sends
desktop input. It does not reuse an existing launcher configuration or installation.

Modes are `immediate`, `normal`, `profiles`, `updater`, `wizard`, `roster` and `ownership`. They exercise
the common entry point and close handling, a two-profile round trip, a deliberately
delayed update-check response, and cancellation of the first-run wizard. The updater
mode substitutes metadata locally; it does not contact GitHub or install an update.
The roster mode verifies case-distinct accounts through the real data worker and
Characters page, including unavailable statistics and recovery, using local fixtures.
Read `run-<id>\result.json` and require both `status: passed` and process exit code 0.
Failures or a 35-second watchdog return a nonzero exit code. Invalid arguments fail
before normal launcher logging. Remove only the diagnostic directories you created
when their reports are no longer needed.

These checks cover the actual frozen Qt application without a desktop window.
They do not claim native window-manager, rendering or retail-gameplay coverage.

The roster mode also checks the degraded-mod Home warning and client-context guard
with local fixtures. It does not require Docker or control the desktop.

The ownership mode seeds duplicate records only in its private fixture. It verifies
the real repair confirmation, background worker, exact backup, preserved package
files and recovered ownership UI, then closes with no running worker threads.
