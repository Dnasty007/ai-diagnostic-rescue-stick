# Supply chain

Checked `builder/manifest.json` against the live b13382 release assets and a HEAD of the Qwen resolve URL. The 2.33 GB GGUF was not downloaded. The three llama.cpp CPU archive pins match GitHub's asset digests. Two download paths do not.

## High — Windows embeddable Python has no file hash

Location: `builder/manifest.json` (`python_embed`), `builder/build-usb.ps1` (`Get-File` then `Expand-Archive`, about lines 68–73).

The URL is the official `https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip` (HEAD 200, `Content-Length: 11133606`). The manifest stores no `sha256`. `Assert-Hash` is never called for this zip, and the zip is extracted immediately. Python.org's `ETag` on that object is `"67f52b65-a9e2a6"` (nginx mtime/size), not a content hash. The sibling `.asc` and `.sigstore` files are not downloaded.

`launch/windows/RescueStick.ps1` prefers `runtime\python\python.exe` and runs it as `python -m rescue_agent serve`. A replaced zip is therefore the process that loads the agent. Extraction happens before the llama zip is hashed, so a bad Python archive is already on the stick if the later llama check fails.

Fix: pin a SHA-256 taken from the official zip, or verify the published sigstore/GPG bundle, and run that check before `Expand-Archive`. Delete the zip on mismatch.

## Medium — Qwen pin is an LFS etag, and the check can be skipped

Location: `builder/manifest.json` (`model.sha256` and `note`); `builder/build-usb.ps1` lines 59–66 and 91–106; `builder/build-usb.sh` lines 63–68.

The pinned digest `2fde00ce69dd4899c70d020845e2638353015bba0fdf161b3eb965f2bca4464e` is exactly the live `X-Linked-ETag` on the Hugging Face resolve URL. The same response's `X-Xet-Hash` is `497a8cc6e20c0cad0f441c9c0503e1624f45447c7310f84eb463aec9ad14f365`, which is the id in the `xet-bridge` CDN URL, and it is not what was pinned. `X-Linked-Size` is `2497280736`, matching `model.bytes`. The manifest note says this value is the LFS object id from 2026-12-16 and tells the operator to pass `-SkipHash` to accept the file without checking it. Git LFS object ids are defined as the SHA-256 of the file bytes, so a full download may still match. This repo did not record a hash computed from the file, and the note documents a bypass instead. The GGUF itself was not hashed here.

Two skips are in the builders:

- `-SkipHash` returns immediately from `Assert-Hash` for every file, including the Windows llama.cpp zip.
- If `Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf` is already present and its length is 2497280736, both scripts skip the hash. PowerShell prints "Model already present." The shell only downloads when the file is missing or the size differs.

A skipped llama check is the code-execution case: after `Expand-Archive`, `RescueStick.ps1` starts the first `llama-server.exe` under `runtime\` with the GGUF. A replaced `llama-server.exe` runs as that process. A replaced `python.exe` runs even when `-SkipHash` is not passed. A substituted GGUF is what the server loads; it is not itself an executable.

Fix: hash the GGUF once and pin that digest. Do not point operators at `-SkipHash`. Keep `-SkipHash` from covering the llama archive, or remove it. Hash an existing model file every time; size is not a substitute. Both scripts already delete the file when a computed digest mismatches — keep that.

## Not a defect — llama.cpp b13382 CPU archives

These URLs are the b13382 release assets, and the manifest SHA-256 values match the GitHub asset digests:

- `llama-b13382-bin-win-cpu-x64.zip` — `20aab477f9245f1924a4daf1f3743b02332351a661ac26da0a2d2ae12c908f68` (27,541,830 bytes)
- `llama-b13382-bin-ubuntu-x64.tar.gz` — `71c79b3b7123e4be81fa3e3751309b64e9c758c710f29dc834ee70991f33d578` (24,610,151 bytes)
- `llama-b13382-bin-macos-arm64.tar.gz` — `e55da094f98870905d23f8bfa01804c17340f1051c611ff4c0144600f1b9a044` (17,711,899 bytes)

Windows hashes the zip before `Expand-Archive`. The shell hashes the Ubuntu tarball before `tarfile.extractall`. A mismatch fails closed unless Windows is run with `-SkipHash`. The release is not marked immutable; a later asset swap would fail these pins rather than run. Neither builder downloads the macOS archive.
