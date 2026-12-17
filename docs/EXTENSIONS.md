# Extensions

Add a tool in `rescue_agent/tools_pc.py` or `rescue_agent/tools_obd.py` and return it from `pc_tools` or `obd_tools`.

```python
Tool(
    name="example_read",
    description="One sentence the model will see.",
    writes=False,
    run=lambda args: {"ok": True, "summary": "what happened", "data": {}},
    validate=lambda args: None,
)
```

Rules for a new tool:

- A read tool must not change disks, firmware, or vehicle controllers.
- A write tool sets `writes=True`, checks its arguments in `validate`, and returns the exact argv from `preview`. The agent will not run it until guided mode and a typed confirmation.
- If the tool targets a device, accept only names that `devices.py` already allows, and refuse the target when `ctx.guard.blocks(device)` returns a message. An unknown stick fails closed.
- Start programs through `run_allowed`. Add the executable name to `ALLOWED` in `proc.py`. Do not call a shell.
- Keep model-supplied text out of the command list. Pass only values you have already checked.
- Cover the refusal path in `tests/test_rescue.py`.

The system prompt lists tools from the registry at startup. You do not edit `prompts/system.txt` to register a tool.

Patches that clear vehicle codes, program a control unit, inject bus messages, or rewrite an infotainment system are out of scope for this repository.
