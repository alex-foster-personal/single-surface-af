# single-surface-af

Scripts that switch a [Deskflow](https://github.com/deskflow/deskflow) shared keyboard and mouse on and off from a Mac, keep it running with a launch agent, and check its health. They are for people who drive Macs and PCs from one keyboard and want a single command and a single config file instead of the Deskflow app.

Started Mon 8 Jun 2026 as a private tool. This public copy was cleaned up and published, with a fresh history, on Wed 23 Dec 2026.

![On stand-ins for Deskflow and the Mac's own commands, one command starts a shared keyboard, the health check finds an old keyboard sharer left running, and off stops Deskflow even when it resists.](docs/demo.svg)

Deskflow does the actual sharing. It is a separate GPL-2.0 program that you install yourself; none of it is included here.

## Requirements

- macOS for the machine running these scripts, as server or client.
- Deskflow installed on every machine. The settings these scripts write were worked out with Deskflow 1.26.
- PCs run Deskflow's own app. These scripts do not run on Windows or Linux.
- The machines can reach each other over TCP on one port (24800 in the example).
- Nothing else: the scripts use `bash`, `openssl`, `lsof`, `nc`, `plutil` and `launchctl` from macOS. The tests need `python3`.

## Install

On the Mac whose keyboard and mouse you want to share:

1. Install Deskflow. Open it once to grant the macOS permissions it asks for (Accessibility, under System Settings, Privacy & Security), turn off its start at login option, and quit it.
2. Clone this repository somewhere permanent. The launch agent runs the scripts from there.
3. Create your config:

   ```sh
   mkdir -p ~/.config/single-surface-af
   cp examples/kvm.conf.example ~/.config/single-surface-af/kvm.conf
   cp examples/deskflow-server.conf.example ~/.config/single-surface-af/deskflow-server.conf
   ```

4. Edit both files. `SCREEN_NAME` must match a screen in the layout, and each PC needs its own screen there.
5. Run `./install.sh`. It creates a TLS certificate, writes `~/Library/LaunchAgents/io.github.alex-foster-personal.single-surface-af.plist` and prints this Mac's fingerprint. It starts nothing.

To keep the config somewhere else, set `SINGLE_SURFACE_CONFIG_DIR` to a full path when running `install.sh`, `kvmctl.sh` and `uninstall.sh`.

## Pair the machines

Connections use TLS, and each side only accepts fingerprints it has been told to trust.

**A PC as client.** In Deskflow on the PC, choose client mode, enter the server's address, set the computer name to the PC's screen name from the layout, and keep TLS on. Start it, and accept the server's fingerprint after comparing it with `./kvmctl.sh fingerprint` on the Mac.

**The PC on the server's side.** After `./kvmctl.sh on`, the first attempt from the PC is rejected, and the log has a `peer fingerprint` line:

```sh
grep -i 'fingerprint' ~/Library/Logs/single-surface-af.log
```

Check that it matches the fingerprint the PC shows, then add it to `~/.config/single-surface-af/tls/trusted-clients` as one line: `v2:sha256:` followed by the 64 hex digits, lower case, without colons.

**A second Mac as client.** Do the install steps there with `ROLE=client`, its own `SCREEN_NAME` and `SERVER=host:port`. Put the output of `./kvmctl.sh fingerprint` from each Mac into the other: the client's into the server's `tls/trusted-clients`, the server's into the client's `tls/trusted-servers`.

## Use

```sh
./kvmctl.sh on             # start in the configured role
./kvmctl.sh off            # stop; this Mac's input controls only this Mac
./kvmctl.sh status         # settings, agent, processes, listening port
./kvmctl.sh doctor         # health check; non-zero exit on any failure
./kvmctl.sh rogue          # keyboard sharing software running or set up outside this tool
./kvmctl.sh role client    # or server; then run "on" again
./kvmctl.sh fingerprint    # this Mac's certificate fingerprint
```

A healthy server looks like this:

```
$ ./kvmctl.sh doctor
== doctor: BACKEND=deskflow ROLE=server ==
   processes: server=1 client=0, listeners on 24800: 1
[OK] no other keyboard sharing process or launch agent found
[OK] healthy
```

## How it works

- `kvm.conf` is the only switch. `on` and `off` edit its `BACKEND=` line.
- The launch agent runs `kvm-launch.sh`, not Deskflow. It reads `kvm.conf`, stands down when it says off, and otherwise generates Deskflow's settings file and runs `deskflow-core` in the configured role. So `launchd` restarting it cannot bring back something you turned off.
- `off` unloads the agent, then waits until no `deskflow-core` server or client is left, using SIGKILL if SIGTERM is ignored. It fails if it cannot confirm that. It works even when other settings are wrong.
- A client is not started until its server answers, because a running client takes a system-wide keyboard event tap. The answer is cached for 60 seconds.
- `doctor` checks the processes for the role, that the server process owns the port, the launch agent, certificate and layout, recent "Too many open files" errors in the log, and other keyboard sharing software. It does not connect to the server port.

## Test

```sh
python3 tests/test_single_surface.py
```

The tests use a temporary home folder and replace `launchctl`, `pgrep`, `pkill`, `lsof` and `nc` with fakes, so they do not touch a running Deskflow. They need macOS.

## Uninstall

```sh
./uninstall.sh
```

This stops Deskflow, unloads and deletes the launch agent and deletes the generated settings file. It keeps your config, certificate, trust files and log. To remove those too, delete `~/.config/single-surface-af` and `~/Library/Logs/single-surface-af.log`. Deskflow itself stays installed.

## Known gaps

- No test runs a real Deskflow or `launchd`, and `install.sh` and `uninstall.sh` are only syntax-checked. Treat a first install as untested and watch the log.
- PCs are set up and kept running by hand.
- `doctor` cannot tell whether the pointer actually crosses between screens. Move it and see.
- Nothing restarts a client that is still running but has lost its session. Run `./kvmctl.sh on` to restart it.
- `off` stops every `deskflow-core` server or client, including one started by the Deskflow app.
- `rogue` reads only `~/Library/LaunchAgents` and the process list, not system launch agents or login items. It matches names, so it can flag an unrelated agent that mentions "barrier" or "synergy" in its command.
- The log is never rotated.

## Licence

Apache-2.0, see [LICENSE](LICENSE). Copyright 2026 Alex Foster. Deskflow is a separate project under GPL-2.0.
