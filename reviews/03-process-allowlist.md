# Process allowlist

`shell=False` is real. `run_allowed` passes a list and `shell=False` (`proc.py` 52–60). On Windows that is `list2cmdline` plus `CreateProcess`, not `cmd.exe /c`. Nothing in `rescue_agent/` sets `shell=True`.

Model text does not choose the program, the flags, or a PowerShell script. `protocol.py` keeps scalar tool arguments. The only model string copied into argv is `device`, after `check_smart_device` or `check_volume` (`tools_pc.py` 201 and 291). `repair_argv` / `check_argv` supply `chkdsk`, `fsck`, `-n`, `-y`, and `/f`. Every `-Command` body is a constant (`tools_pc.py` 23–34, 217, 306; `tools_obd.py` 312–313). `run_allowed` rejects `\n`, `\r`, and NUL (`proc.py` 46–48). With `shell=False`, that device slot cannot add a shell command. No argument-injection path from the model showed up.

## High — the allowlist checks the file name, then runs the path it was given

`proc.py` 43–45 and 60. `tools_pc.py` 153–157 and 75.

`name = Path(argv[0]).name.lower()` accepts any path whose last component is in `ALLOWED`. `Popen` then executes that path. `_run` does not pass the bare name: it passes `shutil.which(argv[0])`, which walks the process PATH. `protected_from_root` calls the runner with bare `findmnt`, so the OS search path applies and the allowlist still only sees `findmnt`. `run_allowed([r"C:\Users\Public\chkdsk.exe", "E:", "/f"])` is allowed. A `powershell.exe` or `chkdsk.exe` earlier on PATH, or a symlink whose name is trusted and whose target is not, is the program that actually starts. `open_agent` uses this runner (`agent.py` 246), including for confirmed `chkdsk /f` and `fsck -y`.

Fix: ignore caller directories. Search only a fixed list (`System32`, `System32\WindowsPowerShell\v1.0`, `/usr/bin`, `/usr/sbin`, `/bin`, `/sbin`, plus an optional vendored `runtime` bin). Require `Path.resolve()` to stay inside that list, and execute that file. Reject every other full path.

## Medium — `RESCUE_TEST_NO_EXEC` changes real runs and looks like success

`proc.py` 49–50. `tools_pc.py` 189, 221–224, 257–261, 292–293, and 75–81.

The production runner returns `ProcResult(0, "", "not executed", False)` whenever the variable is `1`. Launchers never unset it (`launch/windows/RescueStick.ps1`, `launch/rescue-stick.sh`). Tests never set it, so nothing keeps it in the test process. Callers that treat exit code 0 as a finished read report success with empty output: `diskutil list` (`tools_pc.py` 189), `df -hP` (224), and `bcdedit /enum` (261, body is the stderr `not executed`). `_filesystem` returns `ok: True` for a confirmed check or repair that did not run (292–293). The same stub makes `findmnt` produce no SOURCE, so on Linux the stick disk is never added to `protected` (75–81). While the variable stays set, `_filesystem` also skips the write; the protected set is still wrong for the life of the process, and a later call with the variable cleared uses that set.

Fix: do not read this variable inside `run_allowed`. Pass an explicit no-exec flag from tests only. Launchers should unset it. A skipped command must not use return code 0 or `ok: True`. Do not build `protected` from a stub result.

## Low — Windows timeout kills one PID, then waits with no deadline

`proc.py` 58–65.

`creationflags` `0x08000000` is `CREATE_NO_WINDOW` only. On timeout, `proc.kill()` is `TerminateProcess` on that one process, which does stop a direct child (`shell=False`, so the child is `chkdsk`, `powershell`, or `testdisk`, not `cmd.exe`). The following `communicate()` has no timeout. There is no job object and no `taskkill /F /T`. Windows will not close the stdout/stderr pipes while a descendant still has them, so that second read can block forever and `timed_out` is never returned (the same gap as CPython issue 87512). Today’s PowerShell strings are in-process cmdlets, so they do not create that descendant. The stop path does not keep it that way.

Fix: put the process in a job with kill-on-close, and on timeout terminate the job (or `taskkill /F /T`). Bound the drain. On POSIX, start a new session and signal the process group; `proc.kill()` is not `killpg` there either.
