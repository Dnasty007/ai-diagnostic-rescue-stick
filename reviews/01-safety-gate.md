# Safety gate

Reviewed `rescue_agent/safety.py`, `confirm` / propose / `set_mode` in `rescue_agent/agent.py`, the HTTP server, device checks, and `SAFETY.md`. The only write tool is `filesystem_repair`. OBD tools are reads. No vehicle programming, code clear, or bus injection is involved.

## Findings

### High — confirm rechecks the name, not the disk

`agent.py` validates at propose (`agent.py` 146–149) and again in `confirm` (`agent.py` 108–111). `Proposal` (`safety.py` 19–25) stores only the tool, arguments, preview text, and a timestamp. `_validate_fs` (`tools_pc.py` 131–135) calls `check_volume` (`devices.py` 53–70) and `ensure_not_protected` against the set built once in `protected_from_root` (`tools_pc.py` 63–82). `_filesystem` (`tools_pc.py` 289–294) then runs `chkdsk` / `fsck` on that same string.

A name that was legal at propose time still passes after the node is reused. Within the 600s TTL, unplugging a disk commonly frees `E:` or `/dev/sdb1`. The typed name still matches, so the repair hits whatever now has that name. The protected set is not refreshed either, so a rescue device that later lands on the confirmed name is not rejected.

Fix: at propose, store a stable identity (Windows volume serial and size, or Linux `dev_t` / filesystem UUID) plus the argv. At confirm, resolve the name again and refuse if the node is missing or the identity differs. Rebuild the protected set at confirm time.

### Medium — a write can still start after read-only

`RescueHTTPServer` is a `ThreadingHTTPServer` (`server.py` 98). `Gate` and `Agent` have no lock. `confirm` checks `mode == "guided"` (`agent.py` 103–104), then `take`s (`agent.py` 109), then `tool.run` (`agent.py` 111) with no second check. `set_mode("read_only")` (`safety.py` 34–39) only flips the flag and clears `_pending`.

If that switch runs after `take` and before `run`, the proposal is already gone and the repair still executes while the gate is read-only. README’s “switching back throws away a pending confirmation” is true only before `take`. A repair that has already entered `tool.run` is a separate case; aborting `fsck` mid-run is not obviously safer, and I am not calling that a defect.

Fix: one lock around `set_mode`, `propose`, and `confirm`. Under that lock, `take`, re-read the mode, and do not call `run` unless it is still `guided`. Hold the lock through that decision so a concurrent `set_mode("read_only")` cannot land in the gap. The same lock makes the losing double-confirm raise `Gone` instead of `KeyError` from a second `del` (`safety.py` 70–72); delete-before-run already stops a second execution.

### Low — TTL uses the wall clock

Expiry is `time.time()` and `now - created > 600` (`safety.py` 11, 58, 75–77). A forward jump fails safe. A backward jump, common on a rescue PC when the clock is wrong or NTP steps, makes `now - created` small, so the proposal stays confirmable past ten minutes and widens the identity window above.

Fix: stamp and compare with `time.monotonic()`.

### Low — guided at process start skips the “person switches” claim

`SAFETY.md` line 3 says a change runs only after a person switches to guided mode and types the device name. `load_config` (`config.py` 41) and `open_agent` (`agent.py` 250) honor `RESCUE_MODE` or `rescue.json` `mode`. Shipped `rescue.json` is `read_only`, so the default path matches the doc. I am unsure this override is unintentional; the typed check still applies. If the switch itself is required, always construct `Gate("read_only")` and ignore the config mode.

## Checked, no defect of that kind

- TTL: `peek`, `current`, and `take` all call `_drop_expired` (`safety.py` 42–43, 63–72). A proposal older than 600s cannot be confirmed while the clock moves forward. Exact equality at 600s is still inside the window (`>`), which matches a 600s TTL.
- Single use: cancel and success both `take` before any write (`agent.py` 94, 109–111). A wrong typed string does not consume the proposal (`agent.py` 101–102). A second `peek` raises `Gone`.
- Pending replacement: `propose` clears the dict before inserting a new id (`safety.py` 51–60). An in-flight confirm of the old id fails in `take` after the clear. Replacing the proposal cannot run the previous action, and the client cannot submit argv; `confirm` only accepts id, approve, and typed text (`server.py` 51–58).
- Typed confirmation: stripped text must equal the stored canonical `device` (`agent.py` 99–102). The UI shows that same field. Fallback to the tool name applies only when `device` is empty; the repair path stores `check_volume`’s result, so that fallback is not how `filesystem_repair` is approved.
- Read-only, sequential: `propose` rejects a non-guided gate (`safety.py` 49–50`). `_loop` returns without `run` for write tools (`agent.py` 144–167). `set_mode("read_only")` drops pending. The offline checklist only calls read tools, and every OBD tool is `writes=False`. On one thread, a write does not run in read-only mode.
