# Tests

Sixteen tests pass. Strong ones: `test_partitions_and_refusals` and `test_repair_command_is_fixed` lock names and the repair argv; `test_gate_single_use_and_readonly` locks one-shot confirm and the read-only clear; `test_write_blocked_until_guided_and_typed` locks guided mode plus the typed device before `filesystem_repair.run`; `test_package_has_no_vehicle_write_api` bans `CLEAR_DTC`, `clear_dtc`, `can.interface`, `ecu_flash`, and `shell=True`; protocol tests reject a bad tool name and a think-block. The gaps below are paths those tests never reach, not failures in the tests that passed.

## High — protected disk is not detected from a real root

`test_protected_parents` compares a set the test builds. `test_protected_drive_is_refused` replaces `filesystem_repair.validate` with a stub that already raises, so it never calls `protected_from_root` (`rescue_agent/tools_pc.py`), which `open_agent` uses for the directory that contains the stick. `RESCUE_PROTECT` is unread. On Linux that helper adds `parent_disk` of `findmnt -T <root>` and swallows a findmnt error. An empty set makes `is_protected` return false for every name (`rescue_agent/devices.py`), so a check or repair of the stick disk is allowed. The findmnt branch does not run unless `host_kind()` is `linux`.

Test: call `protected_from_root` on a real directory and assert its drive letter is in the set. Call the real `filesystem_check` and `filesystem_repair` validators, with no stub, and assert that letter raises before the runner. Force the Linux branch with a fake runner that returns `/dev/nvme0n1p2`, and assert a partition of that disk is refused. A runner that raises must not be treated as "protect nothing."

## High — `filesystem_check` runs `chkdsk` outside the gate

`filesystem_check` is `writes: False` (`pc_tools` in `tools_pc.py`), so `Agent._loop` runs it with no proposal. `check_argv` is `["chkdsk", "<vol>"]` on Windows and `["fsck", "-n", ...]` on Linux (`devices.py`). `_filesystem` passes that argv to the runner for up to 120 seconds. `test_repair_command_is_fixed` only locks `repair_argv` (`chkdsk /f`, `fsck -y`). The agent repair test replaces `filesystem_repair.run`. Nothing calls `check_argv` or `filesystem_check`. Adding `/f` or pointing the check tool at `repair_argv` would repair a disk with no confirmation, and the suite would stay green.

Test: capturing runner, not a live disk. Run `filesystem_check` for `Z:` and `/dev/sdb1`. Assert the argv is `chkdsk` plus the volume, or `fsck -n` plus the partition, with no `/f`, `/r`, `/x`, or `-y`. Drive a scripted `filesystem_check` through `Agent.chat` and assert `pending` is null only for that argv.

## High — confirm expiry is untested

`Gate._drop_expired` drops a proposal when `now - created > 600` (`CONFIRM_TTL_SECONDS` in `safety.py`). `Agent.confirm` peeks before `tool.run`. The gate test covers take-once and switching back to read-only, not the clock. An expired id that still peeks runs `chkdsk /f` or `fsck -y`. `POST /api/confirm` maps `Gone` to 404 (`server.py`); that status is also untested.

Test: age a guided proposal by 601 seconds, or patch `time.time`. Assert `peek` and `agent.confirm` raise `Gone` and the repair runner is not called. POST that id and assert HTTP 404. A proposal newer than 600 seconds must still run once.

## High — the bind flag is not what the server test checks

`load_config` sets `Config.host` from `RESCUE_BIND` or `rescue.json` `"bind"` (`config.py`). `assert_local_bind` allows only `127.0.0.1`, `localhost`, and `::1`, unless `RESCUE_ALLOW_LAN` is exactly `"1"` (`server.py`). `serve`, `serve_background`, and `main` rely on that. `test_local_bind_refused` only passes `0.0.0.0` with the env var unset. `test_chat_over_http` listens on the default `127.0.0.1` and never reads `config.host`. A check that rejects only `0.0.0.0` still passes, while `RESCUE_BIND` set to a LAN address is what `load_config` will serve. A truthy env test instead of `== "1"` would open the port for `0` or `yes`.

Test: `assert_local_bind` raises for `0.0.0.0`, `::`, and a LAN address, and allows `127.0.0.1`. `RESCUE_ALLOW_LAN=1` allows a non-local host; `0`, `yes`, and unset still raise. `load_config` must copy `RESCUE_BIND` into `config.host`, and `serve_background(agent, host=that)` must raise before accept when the flag is not exactly `1`.

## Medium — HTTP error codes for confirm and mode

`do_POST` maps `ValueError` to 400, `Gone` to 404, and other exceptions to 500 (`server.py`). The page treats `response.ok` as success and then clears the confirm card (`ui/index.html`). `test_chat_over_http` only `urlopen`s a good chat, status, and mode change, so a non-2xx never shows up. A 200 on a bad confirm looks approved and hides the card.

Test: POST `/api/confirm` with the wrong device, assert 400, the runner not called, and a later exact confirm still accepted (the proposal stays). POST an unknown id, assert 404 and no run. POST `/api/mode` with `yolo`, assert 400 and `/api/status` still `read_only`.

## Medium — offline vehicle routing

`Agent._offline` (`agent.py`) selects `obd_ports`, `obd_read`, and `obd_explain` when the text hits `VEHICLE_WORDS` or `CODE_IN_TEXT`. Otherwise it runs the six PC reads. It calls `tool.run` for every planned name and never checks `tool.writes` or the gate. `test_offline_checklist_when_model_is_down` sends "My computer will not boot" and only asserts "checklist" plus some `list_disks` row. Extra tools, including `filesystem_check`, would still pass. Deleting the vehicle branch stays green, and a car message then takes the PC plan.

Test: with `available()` false, chat "check engine P0562" and assert the trace is exactly those three OBD tools, explain saw `P0562`, and no `writes` tool ran. For "My computer will not boot", assert the six PC reads only, not `filesystem_check` or `filesystem_repair`.
