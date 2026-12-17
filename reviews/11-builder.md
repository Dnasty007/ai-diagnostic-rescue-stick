# USB builder

Checked, not defects:

- Neither script partitions or formats a disk. They only mkdir, copy, download, extract, and write `START-HERE.txt`. No diskpart, format, mkfs, dd, parted, or Ventoy.
- `-Target` is resolved with `GetUnresolvedProviderPathFromPSPath`, and every write stays under that path. `-IsoPath` is only the `Copy-Item` source; the file lands in `Target\ISOs` under the source leaf name. `..` in `-Target` is collapsed, not joined onto a second root. The shell script has no IsoPath.
- Llama.cpp sha256 values match the b13382 GitHub attestation (win zip, ubuntu tar.gz, mac tar.gz). Model sha256 and `bytes` (2497280736) match the Hugging Face LFS object, so those pins do not reject the good files. `build-usb.ps1` parses on Windows PowerShell 5.1 with no PS 7-only syntax, and `ConvertFrom-Json` keeps `model.bytes` as Int64.

high, `builder/build-usb.ps1:91-106` and `builder/build-usb.sh:63-68`, a different-sized file at the default GGUF name is downloaded onto that same path. `curl.exe --output` and `urlretrieve` truncate it immediately. On hash failure, `Assert-Hash` (`build-usb.ps1:62-64`) and `check` (`build-usb.sh:51-52`) then delete it. A larger model that reused `Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf`, or a good file lost to a failed retry, is gone. Download to a temp file, hash that, and replace the old file only after the hash matches. If a file is already there and is not the pinned object, leave it.

medium, `builder/build-usb.ps1:95-98` and `builder/build-usb.sh:66-68`, a file whose length equals `model.bytes` is kept with no sha256. Same-size corruption or a swapped file is accepted. `-SkipHash` is the only intentional bypass; this one is silent. Always hash unless `-SkipHash` was passed. In the shell script, `path.read_bytes()` (`build-usb.sh:50`) also loads the whole 2.33 GB into RAM, so a good file can abort the check on a small machine and the next run then trusts the size.

high, `builder/manifest.json:27-30` and `builder/build-usb.ps1:69-73`, the embeddable CPython zip has no sha256 and is extracted with no `Assert-Hash`. Llama.cpp is checked; this interpreter is not, so a substituted zip is accepted. Pin the python.org checksum for `python-3.12.10-embed-amd64.zip` (SBOM package checksum `4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3`) and check it before `Expand-Archive`.

medium, `builder/build-usb.sh:22-24`, `cp -R` of `models/` overwrites a same-named GGUF already on the stick. The Windows copier skips `*.gguf` (`build-usb.ps1:28`) so a re-run does not replace weights. Skip `*.gguf` in the shell copy too. `cp` does not delete a stick model whose name is not in the repo tree.

medium, `builder/build-usb.ps1:76-81`, the rewritten `python*._pth` adds `import site`. `..\..` is the right stick-root entry (python lives in `rescue-stick/runtime/python`) and is enough for `import rescue_agent`. On 3.12.10, `import site` still adds the host user site-packages (CPython issue 120037, not fixed in 3.12). A `._pth` file forces `use_environment = 0`, so `PYTHONNOUSERSITE` in `launch/windows/RescueStick.ps1` cannot stop it, and a host package can shadow the agent. Write only the zip name, `.`, and `..\..`. Leave `import site` commented out.
