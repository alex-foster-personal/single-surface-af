# Contributing

Issues and pull requests are welcome.

- Run `python3 tests/test_single_surface.py` on macOS before opening a pull request.
- The scripts must run under the `bash` 3.2 that ships with macOS.
- A change in behaviour needs a test. Tests must use the fake system commands, never the real `launchctl` or `pkill`.
- Do not add Deskflow code or binaries. It is GPL-2.0 and this repository is Apache-2.0.
- Use made-up names and addresses (`example.com`) in examples, tests and bug reports. Remove host names, addresses and fingerprints from logs you paste.
