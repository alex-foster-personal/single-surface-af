# Notes for coding agents

Shell scripts that run Deskflow from macOS. `lib.sh` holds shared settings and functions, `kvm-launch.sh` is what the launch agent runs, `kvmctl.sh` is the command line.

- Test with `python3 tests/test_single_surface.py`. Do not run `install.sh`, `uninstall.sh` or `kvmctl.sh on|off` to try a change: they act on the real machine and can take away the keyboard of whoever is using it.
- Any new system command that changes or probes the machine needs a fake in the tests.
- Target `bash` 3.2.
- `off` must keep working with a broken config, and must not report success while a `deskflow-core` is still running.
- Do not test the server port by connecting to it from `doctor` or `status`.
- Settings come from `kvm.conf`. A missing one is an error that names it, not a guess.
