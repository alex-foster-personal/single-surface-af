"""Run the scripts against fake system commands in a temporary home folder.

launchctl, pgrep, pkill, lsof and nc are replaced by fakes, so nothing on the
machine is loaded, started, stopped or probed. install.sh and uninstall.sh are only
syntax-checked; the functions install.sh uses are tested directly.
"""
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LABEL = "io.github.alex-foster-personal.single-surface-af"
FAKES = ("launchctl", "pgrep", "pkill", "lsof", "nc")

FAKE = r'''
import json, os, re, sys
from pathlib import Path

name, args = Path(sys.argv[0]).name, sys.argv[1:]
path = Path(os.environ["FAKE_STATE"])
state = json.loads(path.read_text())
state["calls"].append([name] + args)
code = 0
if name == "launchctl":
    verb = args[0]
    if verb == "print":
        code = 0 if state["loaded"] else 113
    elif verb in ("bootstrap", "kickstart"):
        state["loaded"] = True
        state["procs"] = state["procs"] + state["on_start"]
        state["listen"] = state["listen"] + state["listen_on_start"]
    elif verb == "bootout":
        state["loaded"] = False
elif name == "pgrep" and state["pgrep_broken"]:
    code = 3
elif name == "pgrep":
    pattern, flags = args[-1], "".join(args[:-1])
    hits = []
    for pid, command in state["procs"]:
        if "x" in flags:
            found = re.fullmatch(pattern, command.split()[0].rsplit("/", 1)[-1])
        else:
            found = re.search(pattern, command)
        if found:
            hits.append(f"{pid} {command}" if "l" in flags else str(pid))
    print("\n".join(hits), end="\n" if hits else "")
    code = 0 if hits else 1
elif name == "pkill":
    if not (state["unkillable"] or state["stubborn"] and args[0] == "-TERM"):
        state["procs"] = [p for p in state["procs"] if not re.search(args[-1], p[1])]
        state["listen"] = []
elif name == "lsof":
    hits = [str(pid) for port, pid in state["listen"] if f"-iTCP:{port}" in args]
    print("\n".join(hits), end="\n" if hits else "")
    code = 0 if hits else 1
elif name == "nc":
    code = 0 if state["reachable"] else 1
path.write_text(json.dumps(state))
sys.exit(code)
'''

SERVER = [101, "/fake/deskflow-core server -s settings"]
CLIENT = [102, "/fake/deskflow-core client -s settings"]


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.home = self.tmp / "home"
        self.config = self.home / ".config" / "single-surface-af"
        self.agents = self.home / "Library" / "LaunchAgents"
        self.log = self.home / "Library" / "Logs" / "single-surface-af.log"
        for folder in (self.config / "tls", self.agents, self.log.parent):
            folder.mkdir(parents=True)
        fakes = self.tmp / "bin"
        fakes.mkdir()
        for name in FAKES:
            (fakes / name).write_text(f"#!{sys.executable}\n{FAKE}")
            (fakes / name).chmod(0o755)
        self.core = self.tmp / "app" / "deskflow-core"
        self.core.parent.mkdir()
        self.core.write_text('#!/bin/bash\necho "CORE $*"\n')
        self.core.chmod(0o755)
        self.state_file = self.tmp / "state.json"
        self.state(loaded=False, procs=[], listen=[], on_start=[], listen_on_start=[],
                   stubborn=False, unkillable=False, pgrep_broken=False, reachable=True,
                   calls=[])
        self.env = {
            "HOME": str(self.home),
            "PATH": f"{fakes}:/usr/bin:/bin:/usr/sbin:/sbin",
            "FAKE_STATE": str(self.state_file),
            "SSAF_STANDDOWN_SLEEP": "0",
            "SSAF_TERM_WAIT_S": "1",
            "SSAF_START_WAIT_S": "2",
        }
        # Never let a test reach the real commands.
        for name in FAKES:
            self.assertEqual(shutil.which(name, path=self.env["PATH"]), str(fakes / name))
        self.configure()
        (self.config / "tls" / "deskflow.pem").write_text("made-up certificate\n")
        (self.config / "tls" / "trusted-clients").write_text("made-up\n")
        (self.config / "deskflow-server.conf").write_text(
            (ROOT / "examples" / "deskflow-server.conf.example").read_text())

    def configure(self, **changes):
        text = (ROOT / "examples" / "kvm.conf.example").read_text()
        values = {"DESKFLOW_CORE": str(self.core), **changes}
        lines = []
        for line in text.splitlines():
            key = line.split("=", 1)[0]
            lines.append(f"{key}={values[key]}" if key in values else line)
        (self.config / "kvm.conf").write_text("\n".join(lines) + "\n")

    def state(self, **changes):
        data = json.loads(self.state_file.read_text()) if self.state_file.exists() else {}
        if changes:
            data.update(changes)
            self.state_file.write_text(json.dumps(data))
        return data

    def bash(self, *args):
        return subprocess.run(["/bin/bash", *args], env=self.env, capture_output=True,
                              text=True, timeout=60)

    def ctl(self, *args):
        return self.bash(str(ROOT / "kvmctl.sh"), *args)

    def launch(self):
        return self.bash(str(ROOT / "kvm-launch.sh"))

    def lib(self, script):
        # The checkout path is passed as $1, never pasted into the shell code.
        return self.bash("-c", f'set -euo pipefail; source "$1/lib.sh"; {script}',
                         "bash", str(ROOT))

    def install_agent(self):
        result = self.lib('write_agent_plist "$1"')
        self.assertEqual(result.returncode, 0, result.stderr)

    def conf_text(self):
        return (self.config / "kvm.conf").read_text()


class Scripts(unittest.TestCase):
    def test_every_script_parses(self):
        for script in ROOT.glob("*.sh"):
            result = subprocess.run(["/bin/bash", "-n", str(script)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


class Config(Sandbox):
    def test_missing_file_says_what_to_copy(self):
        (self.config / "kvm.conf").unlink()
        result = self.ctl("doctor")
        self.assertEqual(result.returncode, 78)
        self.assertIn("kvm.conf.example", result.stderr)

    def test_bad_values_are_named(self):
        for key, value in (("ROLE", "boss"), ("BACKEND", "other"), ("PORT", ""),
                           ("SCREEN_NAME", "two words"), ("DESKFLOW_CORE", "deskflow")):
            self.configure(**{key: value})
            result = self.ctl("status")
            self.assertEqual(result.returncode, 78, key)
            self.assertIn(key, result.stderr)

    def test_values_are_not_executed(self):
        marker = self.tmp / "ran"
        self.configure(SCREEN_NAME=f"$(touch {marker})")
        self.assertEqual(self.ctl("status").returncode, 78)
        self.assertFalse(marker.exists())

    def test_server_address_cannot_look_like_an_option(self):
        self.configure(ROLE="client", SERVER="-x:24800")
        result = self.ctl("status")
        self.assertEqual(result.returncode, 78)
        self.assertIn("SERVER", result.stderr)

    def test_role_changes_only_the_role_line(self):
        self.assertEqual(self.ctl("role", "client").returncode, 0)
        self.assertIn("ROLE=client\n", self.conf_text())
        self.assertIn("BACKEND=off\n", self.conf_text())
        self.assertEqual(self.ctl("role", "boss").returncode, 64)


class Launcher(Sandbox):
    def test_off_starts_nothing(self):
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("CORE", result.stdout)

    def test_server_writes_settings_and_starts(self):
        self.configure(BACKEND="deskflow")
        result = self.launch()
        settings = self.config / "deskflow-settings.conf"
        self.assertIn(f"CORE server -s {settings}", result.stdout, result.stderr)
        self.assertIn(f"externalConfigFile={self.config}/deskflow-server.conf", settings.read_text())
        self.assertIn("checkPeerFingerprints=true", settings.read_text())

    def test_client_waits_for_the_server(self):
        self.configure(BACKEND="deskflow", ROLE="client")
        self.state(reachable=False)
        first, second = self.launch(), self.launch()
        self.assertNotIn("CORE", first.stdout + second.stdout)
        probes = [c for c in self.state()["calls"] if c[0] == "nc"]
        self.assertEqual(len(probes), 1, "the second start must use the cached answer")

    def test_client_starts_when_the_server_answers(self):
        self.configure(BACKEND="deskflow", ROLE="client")
        result = self.launch()
        self.assertIn("CORE client -s", result.stdout, result.stderr)
        self.assertIn("remoteHost=server.example.com:24800",
                      (self.config / "deskflow-settings.conf").read_text())

    def test_server_without_a_layout_fails(self):
        self.configure(BACKEND="deskflow")
        (self.config / "deskflow-server.conf").unlink()
        result = self.launch()
        self.assertEqual(result.returncode, 78)
        self.assertNotIn("CORE", result.stdout)


class Switch(Sandbox):
    def test_on_needs_the_agent(self):
        result = self.ctl("on")
        self.assertEqual(result.returncode, 78)
        self.assertIn("install.sh", result.stderr)
        self.assertIn("BACKEND=off", self.conf_text())

    def test_on_loads_the_agent_and_checks_the_server(self):
        self.install_agent()
        self.state(on_start=[SERVER], listen_on_start=[[24800, 101]])
        result = self.ctl("on")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("BACKEND=deskflow", self.conf_text())
        self.assertIn(["launchctl", "bootstrap", f"gui/{os.getuid()}",
                       str(self.agents / f"{LABEL}.plist")], self.state()["calls"])

    def test_on_fails_when_another_process_owns_the_port(self):
        self.install_agent()
        self.state(on_start=[SERVER], listen_on_start=[[24800, 999]])
        self.assertEqual(self.ctl("on").returncode, 1)

    def test_off_stops_server_and_client(self):
        self.configure(BACKEND="deskflow")
        self.state(loaded=True, procs=[SERVER, CLIENT])
        result = self.ctl("off")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.state()["procs"], [])
        self.assertIn(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], self.state()["calls"])
        self.assertIn("BACKEND=off", self.conf_text())

    def test_off_fails_when_a_process_survives(self):
        self.state(procs=[SERVER], unkillable=True)
        result = self.ctl("off")
        self.assertEqual(result.returncode, 70, result.stdout + result.stderr)
        self.assertNotIn("[OK] off", result.stdout)

    def test_off_fails_when_it_cannot_check(self):
        self.state(procs=[SERVER], unkillable=True, pgrep_broken=True)
        result = self.ctl("off")
        self.assertEqual(result.returncode, 70, result.stdout + result.stderr)
        self.assertNotIn("[OK] off", result.stdout)

    def test_off_escalates_to_sigkill(self):
        self.state(procs=[SERVER], stubborn=True)
        result = self.ctl("off")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SIGKILL", result.stderr)

    def test_off_leaves_unrelated_processes_alone(self):
        other = [200, "tail -f deskflow-core.log"]
        self.state(procs=[SERVER, other])
        self.ctl("off")
        self.assertEqual(self.state()["procs"], [other])

    def test_off_still_stops_without_a_config(self):
        (self.config / "kvm.conf").unlink()
        self.state(procs=[SERVER])
        self.assertEqual(self.ctl("off").returncode, 78)
        self.assertEqual(self.state()["procs"], [])


class Doctor(Sandbox):
    def healthy_server(self):
        self.configure(BACKEND="deskflow")
        self.install_agent()
        self.state(loaded=True, procs=[SERVER], listen=[[24800, 101]])

    def assert_fails(self, text):
        result = self.ctl("doctor")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(text, result.stdout)

    def test_healthy_server(self):
        self.healthy_server()
        result = self.ctl("doctor")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_healthy_when_off(self):
        result = self.ctl("doctor")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_healthy_client(self):
        self.configure(BACKEND="deskflow", ROLE="client")
        self.install_agent()
        self.state(loaded=True, procs=[CLIENT])
        result = self.ctl("doctor")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_running_while_off(self):
        self.state(procs=[CLIENT])
        self.assert_fails("BACKEND=off but Deskflow is running")

    def test_two_servers(self):
        self.healthy_server()
        self.state(procs=[SERVER, [103, SERVER[1]]])
        self.assert_fails("found 2")

    def test_screen_missing_from_layout(self):
        self.healthy_server()
        self.configure(BACKEND="deskflow", SCREEN_NAME="someone-else")
        self.assert_fails("no screen called someone-else")

    def test_out_of_file_descriptors(self):
        self.healthy_server()
        now = subprocess.check_output(["date", "+%Y-%m-%dT%H:%M:%S"], text=True).strip()
        self.log.write_text(f"[{now}.000] ERROR: Too many open files\n" * 2)
        self.assert_fails("out of file descriptors")

    def test_old_keyboard_sharing_process(self):
        self.healthy_server()
        self.state(procs=[SERVER, [300, "/opt/example/synergyc host.example.com"]])
        self.assert_fails("synergyc")

    def test_another_launch_agent(self):
        self.healthy_server()
        (self.agents / "com.example.other.plist").write_bytes(plistlib.dumps(
            {"Label": "com.example.other",
             "ProgramArguments": ["/Applications/Example/deskflow-core", "client"]}))
        self.assert_fails("com.example.other.plist")

    def test_another_launch_agent_that_only_sets_program(self):
        self.healthy_server()
        (self.agents / "com.example.program.plist").write_bytes(plistlib.dumps(
            {"Label": "com.example.program", "Program": "/Applications/Example/synergy-core"}))
        self.assert_fails("com.example.program.plist")

    def test_unrelated_launch_agent(self):
        self.healthy_server()
        (self.agents / "com.example.unrelated.plist").write_bytes(plistlib.dumps(
            {"Label": "com.example.unrelated", "ProgramArguments": ["/usr/bin/true"],
             "StandardOutPath": "/tmp/deskflow.log"}))
        result = self.ctl("doctor")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class Install(Sandbox):
    def test_agent_plist(self):
        self.install_agent()
        with open(self.agents / f"{LABEL}.plist", "rb") as handle:
            plist = plistlib.load(handle)
        self.assertEqual(plist["Label"], LABEL)
        self.assertEqual(plist["ProgramArguments"], ["/bin/bash", f"{ROOT}/kvm-launch.sh"])
        self.assertEqual(plist["EnvironmentVariables"]["SINGLE_SURFACE_CONFIG_DIR"], str(self.config))

    def test_relative_config_folder_is_refused(self):
        self.env["SINGLE_SURFACE_CONFIG_DIR"] = "relative/folder"
        result = self.lib('write_agent_plist "$1"')
        self.assertEqual(result.returncode, 78, result.stderr)
        self.assertFalse((self.agents / f"{LABEL}.plist").exists())

    def test_certificate_and_fingerprint(self):
        (self.config / "tls" / "deskflow.pem").unlink()
        made = self.lib("load_config; ensure_certificate")
        self.assertEqual(made.returncode, 0, made.stderr)
        cert = self.config / "tls" / "deskflow.pem"
        text = cert.read_text()
        self.assertIn("PRIVATE KEY", text)
        self.assertIn("BEGIN CERTIFICATE", text)
        self.assertEqual(cert.stat().st_mode & 0o077, 0)
        self.assertRegex(self.ctl("fingerprint").stdout.strip(), r"^v2:sha256:[0-9a-f]{64}$")
        self.lib("load_config; ensure_certificate")
        self.assertEqual(cert.read_text(), text, "an existing certificate is never replaced")


if __name__ == "__main__":
    unittest.main()
