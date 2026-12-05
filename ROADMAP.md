# v1.1 roadmap — password-protected ZIPs

Status: v1.1 release candidate committed on release/v1.1. Ordinary and policy tests pass; real AES and independent interoperability tests are pending because the sandbox cannot download the backend. GitHub Actions is not a release dependency. Run the documented local validator and record the results before promoting to the stable branch. Native Explorer desktop behavior remains unvalidated.

## User experience

- `zipit --encrypt [paths ...]`: create an AES-encrypted ZIP. Prompt for a password twice with hidden input; never print it, store it in settings or place it in a command-line argument.
- `zipit --extract encrypted.zip`: recognize supported encryption and prompt once per archive, with clear wrong-password and unsupported-format errors. Continue to support unencrypted ZIPs and multiple selected ZIPs. `--check` and `--verify` must authenticate encrypted entries as applicable.
- Windows Explorer: add **ZIP selection (password protected)** via the existing Send To mechanism; use a secure password-entry dialog. Extraction of encrypted selections should prompt when required. Cancellation must not leave incomplete archives or folders.
- Optional settings can choose an encryption preference or prompt policy only; never persist passwords. Noninteractive automation must use an explicitly designed protected input mechanism (for example, a password file descriptor), not plaintext argv, shell history or environment defaults.

## Large-scope protection (v1.1)

Require per-invocation confirmation before scanning recognized broad sources (home/profile, system/application-data, drive/share and mounted roots), or when scanned included inputs reach 5 GiB or 50,000 entries. Terminal consent requires uppercase `YES`; Explorer defaults to No; noninteractive use fails closed unless `--confirm-large` was explicitly supplied. The override cannot be persisted. Windows root archiving requires an explicit destination outside the selected roots; POSIX `/` remains unsupported. Preserve no-overwrite, link-rejection and cleanup safeguards even after confirmation.

## Implementation strategy

Use an audited implementation of WinZip AES (prefer AES-256) via an optional dependency/backend, after verifying maintenance status, license compatibility, Python version support and interoperability. Python's standard `zipfile` does not create encrypted ZIPs; do not invent cryptography or silently fall back to legacy ZipCrypto. Keep the existing standard-library path and zero third-party runtime dependencies for unencrypted use. Select the backend only after evaluating its supported format, authenticated-encryption behavior, password handling and platform packaging.

ZIP AES does not normally encrypt filenames or other central-directory metadata. Explain this limitation at creation and in documentation; password protection is not a confidentiality guarantee for names, nor a substitute for strong passphrases and secure password delivery. Do not claim that Python can guarantee memory zeroization. Passwords must never be logged, echoed, placed in settings, embedded in filenames, or included in error messages.

## Acceptance criteria

1. Round-trip encrypted files, empty directories, Unicode and large inputs using independent compatible tools on Windows, macOS and Linux. Verify interoperability with documented tools (such as 7-Zip); do not assume built-in OS extractors support AES ZIPs.
2. Wrong password, corrupted ciphertext/authentication data, cancellation and missing backend produce actionable errors and no published partial output. No weak or plaintext fallback.
3. Preserve v1.0 no-overwrite, path-validation, link-rejection, batch-extraction, manifest and cleanup safeguards. Authenticate encrypted entry data before reporting success; test malicious archive paths with encryption as well as ordinary ZIPs.
4. Demonstrate that passwords are not present in process arguments, settings, logs or command history. Test prompt behavior in terminals and Explorer, including cancel and wrong-password retry.
5. Test broad/large scope detection, cancellation before output or password entry, quiet and unattended behavior, explicit override, root destination constraints and Explorer dialog dispatch.
6. Pass the full local release validator with the pinned AES backend and independent 7-Zip; repeat on each supported platform before claiming cross-platform validation. Perform native Windows desktop tests before calling the Explorer encryption flow validated. Preserve test evidence and document any platform-specific skips. Document the optional installation and backend dependency tradeoff.
