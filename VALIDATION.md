# v1.2.0 P1+P2 candidate validation

## Executed in the development sandbox

- Linux, Python 3.13.5; 130 tests run, 118 passed, 0 failures, 12 skips (11 AES-dependent tests and one native Windows drive-destination test).
- P2 regression tests cover encoded Windows file-drop commands and failure handling, successful batch outputs, dry-run side effects, settings redaction and diagnostic status, cancellation during single-file compression/extraction/verification, prompt dispatch/masking, missing GUI behavior and help.
- Wheel built without network access. Verified both `zipit.py` and `zipit_desktop.py` are included. An isolated virtual-environment install, version/doctor calls, verified compression, extraction and byte-for-byte round trip passed. The POSIX manual launcher with both sibling modules also passed a verified compression smoke test.
- The pipx install test in an isolated pipx home was blocked before installing zipit: pipx required a shared `pip>=23.1` upgrade unavailable from the offline package source. No pipx-specific install/update success is claimed.
- The strict release validator refused to pass without the pinned AES backend. This is the expected fail-closed behavior; it is not a release acceptance pass.

## Windows acceptance still required

Extract the source candidate to a new directory. In that directory, create a virtual environment, install `.[encryption]` and run `validate_release.py` with independent 7-Zip available on PATH, as described in README.md. Retain the actual result and explain any skips. Exercise ordinary and encryption-enabled pipx installs/updates, the manual Windows installer, actual Explorer selection and clipboard paste, scope confirmations, password masking, cancellation during a large file and the effect of cancellation after publication. Test the P1 safe-publication semantics on actual intended destination storage, including mapped/network storage if used. Do not claim support from mock tests alone.

Native Windows field behavior, real AES tests and pipx acceptance remain open. Linux/macOS native cross-platform validation is deferred, not silently accepted. No GitHub Actions dependency. License approval and stable version tagging remain separate release decisions.
