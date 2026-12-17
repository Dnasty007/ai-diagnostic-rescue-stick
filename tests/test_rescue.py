"""Unit tests that do not need a model, a USB stick, or a vehicle."""

from __future__ import annotations

import json
import os
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from rescue_agent.agent import open_agent
from rescue_agent.config import Config
from rescue_agent.devices import (
    check_obd_port,
    check_smart_device,
    check_volume,
    is_protected,
    repair_argv,
)
from rescue_agent.llm import ScriptedLLM
from rescue_agent.proc import ProcResult, resolve_program
from rescue_agent.protect import StickGuard, guard_from_linux, guard_from_windows_map, stick_guard
from rescue_agent.protocol import parse_action, seal_tool_text
from rescue_agent.safety import Gate
from rescue_agent.server import assert_local_bind, serve_background
from rescue_agent.tools_obd import obd_explain
from rescue_agent.tools_pc import Context, pc_tools

ROOT = Path(__file__).resolve().parents[1]


def _config() -> Config:
    return Config(root=ROOT, mode="read_only")


class DeviceTests(unittest.TestCase):
    def test_partitions_and_refusals(self) -> None:
        self.assertEqual(check_volume("/dev/sdb1", "linux"), "/dev/sdb1")
        self.assertEqual(check_volume("/dev/nvme0n1p2", "linux"), "/dev/nvme0n1p2")
        self.assertEqual(check_volume("e:", "windows"), "E:")
        with self.assertRaises(ValueError):
            check_volume("/dev/sdb", "linux")
        with self.assertRaises(ValueError):
            check_volume("/dev/sdb1;rm", "linux")
        with self.assertRaises(ValueError):
            check_volume("$(rm)", "windows")
        with self.assertRaises(ValueError):
            check_volume("/dev/sdb1", "mac")

    def test_protected_parents(self) -> None:
        self.assertTrue(is_protected("/dev/sdb1", {"/dev/sdb"}))
        self.assertTrue(is_protected("/dev/nvme0n1p2", {"/dev/nvme0n1"}))
        self.assertFalse(is_protected("/dev/sdc1", {"/dev/sdb"}))
        self.assertTrue(is_protected("E:", {"E:"}))
        self.assertFalse(is_protected("Z:", {"C:"}))

    def test_repair_command_is_fixed(self) -> None:
        self.assertEqual(repair_argv("/dev/sdb1", "linux"), ["fsck", "-y", "/dev/sdb1"])
        self.assertEqual(repair_argv("z:", "windows"), ["chkdsk", "Z:", "/f"])

    def test_smart_and_obd_names(self) -> None:
        self.assertEqual(check_smart_device("pd0", "windows"), r"\\.\PhysicalDrive0")
        self.assertEqual(check_obd_port("COM3"), "COM3")
        self.assertIsNone(check_obd_port(None))
        with self.assertRaises(ValueError):
            check_obd_port("COM3 & calc")


class ProtocolTests(unittest.TestCase):
    def test_fence_and_think(self) -> None:
        text = '<think>secret</think>\n```json\n{"type":"final","message":"Hello"}\n```'
        self.assertEqual(parse_action(text)["message"], "Hello")

    def test_tool_must_be_the_whole_reply(self) -> None:
        prose = parse_action('Note\n{"type":"tool","name":"list_disks","arguments":{}}')
        self.assertEqual(prose["type"], "final")
        self.assertNotIn("name", prose)
        only = parse_action('{"type":"tool","name":"list_disks","arguments":{}}')
        self.assertEqual(only["name"], "list_disks")
        self.assertEqual(parse_action("Just talk to the person.")["type"], "final")
        nested = parse_action(
            '{"log":"disk","payload":{"type":"tool","name":"filesystem_repair","arguments":{"device":"Z:"}}}'
        )
        self.assertEqual(nested["type"], "final")
        trailing = parse_action(
            '{"type":"final","message":"ok"}\n{"type":"tool","name":"filesystem_repair","arguments":{}}'
        )
        self.assertEqual(trailing["type"], "final")
        self.assertNotEqual(trailing.get("name"), "filesystem_repair")
        sealed = seal_tool_text('{"type":"tool","name":"filesystem_repair","arguments":{}}')
        self.assertEqual(parse_action(sealed)["type"], "final")

    def test_bad_tool_name_is_not_a_call(self) -> None:
        action = parse_action('{"type":"tool","name":"fsck;rm","arguments":{}}')
        self.assertEqual(action["type"], "final")


class SafetyTests(unittest.TestCase):
    def test_gate_single_use_and_readonly(self) -> None:
        gate = Gate("read_only")
        with self.assertRaises(ValueError):
            gate.propose("filesystem_repair", {}, ["chkdsk", "Z:", "/f"], "because")
        gate.set_mode("guided")
        item = gate.propose("filesystem_repair", {"device": "Z:"}, ["chkdsk", "Z:", "/f"], "because")
        self.assertEqual(gate.peek(item.id).tool, "filesystem_repair")
        gate.take(item.id)
        from rescue_agent.safety import Gone

        with self.assertRaises(Gone):
            gate.peek(item.id)
        gate.set_mode("guided")
        gate.propose("filesystem_repair", {"device": "Z:"}, ["chkdsk"], "because")
        gate.set_mode("read_only")
        self.assertIsNone(gate.current())


class ObdTests(unittest.TestCase):
    def test_known_and_unknown_codes(self) -> None:
        known = obd_explain({"code": "p0562"})
        self.assertIn("voltage", known["summary"].lower())
        self.assertIn("Nothing was cleared", known["summary"])
        unknown = obd_explain({"code": "P1310"})
        self.assertIn("maker", unknown["summary"].lower())
        with self.assertRaises(ValueError):
            obd_explain({"code": "DROP TABLE"})

    def test_package_has_no_vehicle_write_api(self) -> None:
        text = "\n".join(path.read_text(encoding="utf-8") for path in (ROOT / "rescue_agent").rglob("*.py"))
        for banned in ("CLEAR_DTC", "clear_dtc", "can.interface", "ecu_flash", "shell=True"):
            self.assertNotIn(banned, text)


class AgentTests(unittest.TestCase):
    def _agent(self, script: list[dict]):
        return open_agent(_config(), llm=ScriptedLLM(script))

    def _arm(self, agent, token: str = "disk-id-1", mount: str = "unmounted") -> None:
        protected = frozenset({"C:"}) if os.name == "nt" else frozenset({"/dev/sda"})
        agent.ctx.guard = StickGuard(True, protected, "test")
        agent.ctx.mount_state = lambda device: mount
        agent.ctx.identify = lambda device: token

    def test_read_tool_then_answer(self) -> None:
        agent = self._agent(
            [
                {"content": '{"type":"tool","name":"host_summary","arguments":{}}'},
                {"content": '{"type":"final","message":"The machine is up."}'},
            ]
        )
        out = agent.chat("What is this computer?")
        self.assertIn("machine is up", out["reply"].lower())
        self.assertEqual(out["trace"][0]["tool"], "host_summary")
        self.assertIsNone(out["pending"])

    def test_write_blocked_until_guided_and_typed(self) -> None:
        if os.name == "nt":
            requested, canonical, program = "z:", "Z:", "chkdsk"
        else:
            requested, canonical, program = "/dev/sdz1", "/dev/sdz1", "fsck"
        token = "disk-id-1"
        script = [{"content": json.dumps({"type": "tool", "name": "filesystem_repair", "arguments": {"device": requested}})}]
        agent = self._agent(script)
        self._arm(agent, token)
        calls = []
        agent.tools["filesystem_repair"].run = lambda args: calls.append(dict(args)) or {"ok": True, "summary": "ran", "data": None}
        blocked = agent.chat("Repair the spare disk")
        self.assertIsNone(blocked["pending"])
        self.assertIn("read-only", blocked["reply"].lower())
        self.assertEqual(calls, [])

        agent.llm.script.append(
            {"content": json.dumps({"type": "tool", "name": "filesystem_repair", "arguments": {"device": requested}})}
        )
        agent.set_mode("guided")
        proposed = agent.chat("Repair the spare disk")
        self.assertEqual(calls, [])
        self.assertEqual(proposed["pending"]["arguments"]["device"], canonical)
        self.assertEqual(proposed["pending"]["identity"], token)
        self.assertEqual(proposed["pending"]["preview"][0], program)
        with self.assertRaises(ValueError):
            agent.confirm(proposed["pending"]["id"], True, canonical)
        self.assertEqual(calls, [])
        self.assertIsNotNone(agent.gate.current())
        agent.confirm(proposed["pending"]["id"], True, token)
        self.assertEqual(calls, [{"device": canonical}])

    def test_identity_change_does_not_run_or_consume(self) -> None:
        device = "Z:" if os.name == "nt" else "/dev/sdz1"
        token = "disk-id-1"
        agent = self._agent(
            [{"content": json.dumps({"type": "tool", "name": "filesystem_repair", "arguments": {"device": device}})}]
        )
        self._arm(agent, token)
        agent.set_mode("guided")
        calls = []
        agent.tools["filesystem_repair"].run = lambda args: calls.append(dict(args)) or {"ok": True, "summary": "ran", "data": None}
        proposed = agent.chat("Repair the spare disk")
        agent.ctx.identify = lambda name: "disk-id-2"
        with self.assertRaises(ValueError):
            agent.confirm(proposed["pending"]["id"], True, token)
        self.assertEqual(calls, [])
        self.assertEqual(agent.gate.current().id, proposed["pending"]["id"])

    def test_mounted_or_unknown_volume_is_refused(self) -> None:
        device = "Z:" if os.name == "nt" else "/dev/sdz1"
        agent = self._agent(
            [{"content": json.dumps({"type": "tool", "name": "filesystem_repair", "arguments": {"device": device}})}]
        )
        self._arm(agent, mount="mounted")
        agent.set_mode("guided")
        mounted = agent.chat("Repair the spare disk")
        self.assertIsNone(mounted["pending"])
        self.assertIn("mounted", mounted["reply"].lower())
        agent.llm.script.append(
            {"content": json.dumps({"type": "tool", "name": "filesystem_repair", "arguments": {"device": device}})}
        )
        self._arm(agent, mount="unknown")
        unknown = agent.chat("Repair the spare disk")
        self.assertIsNone(unknown["pending"])
        self.assertIn("unmounted", unknown["reply"].lower())

    def test_unknown_stick_refuses_the_real_validator(self) -> None:
        device = "Z:" if os.name == "nt" else "/dev/sdz1"
        agent = self._agent(
            [{"content": json.dumps({"type": "tool", "name": "filesystem_repair", "arguments": {"device": device}})}]
        )
        self._arm(agent)
        agent.ctx.guard = StickGuard(False, frozenset(), "overlay")
        agent.set_mode("guided")
        out = agent.chat("repair it")
        self.assertIsNone(out["pending"])
        self.assertIn("could not be identified", out["reply"].lower())

    def test_filesystem_check_requires_confirmation(self) -> None:
        device = "Z:" if os.name == "nt" else "/dev/sdz1"
        agent = self._agent(
            [{"content": json.dumps({"type": "tool", "name": "filesystem_check", "arguments": {"device": device}})}]
        )
        self._arm(agent)
        calls = []
        agent.tools["filesystem_check"].run = lambda args: calls.append(dict(args)) or {"ok": True, "summary": "ran", "data": None}
        blocked = agent.chat("Check the spare disk")
        self.assertIsNone(blocked["pending"])
        self.assertEqual(calls, [])
        self.assertTrue(agent.tools["filesystem_check"].writes)

    def test_offline_checklist_when_model_is_down(self) -> None:
        class Down:
            def available(self):
                return False, "connection refused"

            def chat(self, messages):
                raise AssertionError("offline mode must not call the model")

        agent = open_agent(_config(), llm=Down())
        out = agent.chat("My computer will not boot")
        self.assertIn("checklist", out["reply"].lower())
        self.assertIn("platform", out["reply"].lower())
        names = [item["tool"] for item in out["trace"]]
        self.assertIn("list_disks", names)
        self.assertNotIn("filesystem_check", names)
        self.assertNotIn("filesystem_repair", names)
        self.assertNotIn("newline or a null", out["reply"])


class DiskGuardTests(unittest.TestCase):
    def test_linux_unresolved_sources_fail_closed(self) -> None:
        for source, pkname in (
            ("overlay", "sdb"),
            ("", None),
            ("/dev/mapper/ventoy", "sdb"),
            ("/dev/loop0", "loop0"),
            ("/dev/dm-0", "sda"),
            ("/dev/sdb1", "sda"),
        ):
            guard = guard_from_linux(source, pkname)
            self.assertFalse(guard.confident, source)
            self.assertIsNotNone(guard.blocks("/dev/sdc1"))

    def test_linux_raw_node_protects_the_whole_disk(self) -> None:
        guard = guard_from_linux("/dev/sdb1", "sdb")
        self.assertTrue(guard.confident)
        self.assertIsNotNone(guard.blocks("/dev/sdb1"))
        self.assertIsNotNone(guard.blocks("/dev/sdb2"))
        self.assertIsNone(guard.blocks("/dev/sdc1"))

    def test_windows_map_protects_every_letter_on_the_stick(self) -> None:
        rows = [
            {"letter": "C:", "disk": 0},
            {"letter": "E:", "disk": 1},
            {"letter": "F:", "disk": 1},
        ]
        guard = guard_from_windows_map(rows, "E:")
        self.assertTrue(guard.confident)
        self.assertIsNotNone(guard.blocks("E:"))
        self.assertIsNotNone(guard.blocks("F:"))
        self.assertIsNone(guard.blocks("C:"))
        self.assertIsNone(guard.blocks("Z:"))
        self.assertFalse(guard_from_windows_map(rows, "Z:").confident)
        self.assertFalse(guard_from_windows_map([], "E:").confident)

    def test_windows_queries_do_not_contain_newlines(self) -> None:
        from rescue_agent.protect import PS_DISK_MAP
        from rescue_agent.tools_pc import PS_DISKS, PS_EVENTS

        for script in (PS_DISK_MAP, PS_DISKS, PS_EVENTS):
            self.assertNotIn("\n", script)
            self.assertNotIn("\r", script)

    def test_findmnt_failure_does_not_protect_nothing(self) -> None:
        def boom(argv, timeout=25, kill_on_timeout=True):
            raise OSError("no findmnt")

        guard = stick_guard(ROOT, runner=boom, host="linux")
        self.assertFalse(guard.confident)
        self.assertIsNotNone(guard.blocks("/dev/sdb1"))

    def test_findmnt_partition_protects_that_disk(self) -> None:
        def runner(argv, timeout=25, kill_on_timeout=True):
            if argv[0] == "findmnt":
                return ProcResult(0, "/dev/nvme0n1p2\n", "", False)
            if argv[0] == "lsblk":
                return ProcResult(0, "nvme0n1\n", "", False)
            raise AssertionError(argv)

        guard = stick_guard(ROOT, runner=runner, host="linux")
        self.assertTrue(guard.confident)
        self.assertIsNotNone(guard.blocks("/dev/nvme0n1p3"))
        self.assertIsNone(guard.blocks("/dev/sda1"))

    def test_check_is_confirmed_and_not_killed(self) -> None:
        seen = []

        def runner(argv, timeout=25, kill_on_timeout=True):
            seen.append((list(argv), timeout, kill_on_timeout))
            return ProcResult(0, "clean", "", False)

        host = "windows" if os.name == "nt" else "linux"
        device = "Z:" if host == "windows" else "/dev/sdb1"
        protected = frozenset({"C:"}) if host == "windows" else frozenset({"/dev/sda"})
        ctx = Context(
            host=host,
            guard=StickGuard(True, protected, "test"),
            runner=runner,
            root=ROOT,
            mount_state=lambda name: "unmounted",
            identify=lambda name: "disk-id-1",
        )
        tools = {tool.name: tool for tool in pc_tools(ctx)}
        self.assertTrue(tools["filesystem_check"].writes)
        checked = tools["filesystem_check"].run({"device": device})
        argv, timeout, kill = seen[0]
        self.assertEqual(argv[0], "chkdsk" if host == "windows" else "fsck")
        self.assertNotIn("/f", argv)
        self.assertNotIn("-y", argv)
        self.assertIsNone(timeout)
        self.assertFalse(kill)
        self.assertTrue(checked["ok"])
        seen.clear()
        tools["filesystem_repair"].run({"device": device})
        repair_argv_seen, repair_timeout, repair_kill = seen[0]
        if host == "windows":
            self.assertEqual(repair_argv_seen, ["chkdsk", "Z:", "/f"])
        else:
            self.assertEqual(repair_argv_seen, ["fsck", "-y", "/dev/sdb1"])
        self.assertIsNone(repair_timeout)
        self.assertFalse(repair_kill)
        seen.clear()
        listed = tools["testdisk_list"].run({})
        self.assertEqual(seen, [])
        self.assertIn("not launched", listed["summary"].lower())
        with self.assertRaises(ValueError):
            ctx.mount_state = lambda name: "mounted"
            tools["filesystem_check"].validate({"device": device})


class ProgramPinTests(unittest.TestCase):
    def test_paths_and_testdisk_are_refused(self) -> None:
        with self.assertRaises(PermissionError):
            resolve_program(r"C:\Users\Public\chkdsk.exe")
        with self.assertRaises(PermissionError):
            resolve_program("testdisk")
        if os.name == "nt":
            found = resolve_program("chkdsk").lower()
            self.assertIn("system32", found)
            self.assertTrue(found.endswith("chkdsk.exe"))
            shell = resolve_program("powershell").lower()
            self.assertTrue(shell.endswith("powershell.exe"))
            self.assertIn("windowspowershell", shell)
        package = "\n".join(path.read_text(encoding="utf-8") for path in (ROOT / "rescue_agent").rglob("*.py"))
        self.assertNotIn("RESCUE_TEST_NO_EXEC", package)
        self.assertNotIn("shutil.which", package)


class SupplyChainTests(unittest.TestCase):
    def test_python_zip_is_pinned_and_autorun_name_is_real(self) -> None:
        manifest = json.loads((ROOT / "builder" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(
            manifest["python_embed"]["sha256"],
            "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3",
        )
        self.assertEqual(
            manifest["systemrescue"]["sha256"],
            "b71b98ba6b92145524cb1a72206b9888a59861ad6fb05d127faf618ca0136891",
        )
        self.assertEqual(
            manifest["ventoy"]["windows"]["sha256"],
            "08c5b2ffabcb81da89eb24fc3607842cb58ada3ee67579f16682208aef685b00",
        )
        prepare = (ROOT / "builder" / "prepare-usb.ps1").read_text(encoding="utf-8")
        self.assertIn("ERASE-PHYDRIVE-", prepare)
        self.assertNotIn("NOUSBCheck", prepare)
        guide = (ROOT / "docs" / "AI-INSTALL.md").read_text(encoding="utf-8")
        self.assertIn("prepare-usb.ps1 -List", guide)
        self.assertIn("ERASE-PHYDRIVE-N", guide)
        ps1 = (ROOT / "builder" / "build-usb.ps1").read_text(encoding="utf-8")
        runtime = ps1.split("if ($DownloadRuntime)")[1].split("if ($DownloadModel)")[0]
        self.assertLess(runtime.find("python_embed.sha256"), runtime.find("Expand-Archive"))
        self.assertNotIn("import site", runtime)
        self.assertIn("autorun0", ps1)
        self.assertIn(".partial", ps1)
        shell = (ROOT / "builder" / "build-usb.sh").read_text(encoding="utf-8")
        self.assertIn("autorun0", shell)
        self.assertIn(".partial", shell)
        self.assertNotIn("st_size", shell)
        self.assertIn("*.gguf", shell)
        script = (ROOT / "live" / "autorun" / "autorun0").read_text(encoding="utf-8")
        self.assertIn('"$base"/*/*/*/*', script)
        self.assertIn("--background", script)
        self.assertFalse((ROOT / "live" / "autorun" / "autorun-rescue").exists())
        launcher = (ROOT / "launch" / "windows" / "RescueStick.ps1").read_text(encoding="utf-8")
        self.assertIn('"-s"', launcher)
        self.assertIn('"-B"', launcher)


class ServerTests(unittest.TestCase):
    def test_local_bind_refused(self) -> None:
        with self.assertRaises(ValueError):
            assert_local_bind("0.0.0.0")

    def test_chat_over_http(self) -> None:
        agent = open_agent(
            _config(),
            llm=ScriptedLLM([{"content": '{"type":"final","message":"Ready."}'}]),
        )
        httpd = serve_background(agent)
        port = httpd.server_address[1]
        try:
            self._post(port, "/api/chat", {"message": "hello"})
            status = self._get(port, "/api/status")
            self.assertEqual(status["mode"], "read_only")
            changed = self._post(port, "/api/mode", {"mode": "guided"})
            self.assertEqual(changed["mode"], "guided")
            agent.gate.propose(
                "filesystem_repair",
                {"device": "Z:"},
                ["chkdsk", "Z:", "/f"],
                "because",
                identity="win:ABC:1",
            )
            status = self._get(port, "/api/status")
            self.assertEqual(status["pending"], {"waiting": True, "tool": "filesystem_repair"})
            self.assertNotIn("win:ABC", json.dumps(status))
            self.assertNotIn("id", status["pending"])
        finally:
            httpd.shutdown()
            threading.Thread(target=httpd.server_close, daemon=True).start()

    def test_foreign_origin_is_refused(self) -> None:
        agent = open_agent(
            _config(),
            llm=ScriptedLLM([{"content": '{"type":"final","message":"Ready."}'}]),
        )
        httpd = serve_background(agent)
        port = httpd.server_address[1]
        try:
            data = json.dumps({"message": "hello"}).encode("utf-8")
            request = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/chat",
                data=data,
                headers={"Content-Type": "application/json", "Origin": "http://evil.example"},
            )
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(request, timeout=10)
            self.assertEqual(caught.exception.code, 400)
            caught.exception.close()
        finally:
            httpd.shutdown()
            threading.Thread(target=httpd.server_close, daemon=True).start()

    def _post(self, port: int, path: str, payload: dict) -> dict:
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            body = json.loads(response.read().decode("utf-8"))
        self.assertIn("Ready.", body.get("reply", "")) if path == "/api/chat" else None
        return body

    def _get(self, port: int, path: str) -> dict:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
