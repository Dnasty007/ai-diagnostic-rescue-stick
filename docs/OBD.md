# OBD-II module

This module is optional. PC diagnostics do not import it.

## Install

On a computer you trust, with a network, from the stick root:

```text
pip install -r requirements-obd.txt
```

The Windows embeddable interpreter does not include pip until you add it. Using the host `py -3` during a portable session is fine when Python is already installed. The embeddable build is there for machines that have none. Vehicle reads can wait until a machine with the library is available.

## Use

1. Park, brake set, ignition on.
2. Plug the adapter into the OBD-II connector and into this computer.
3. Ask the agent to read the codes, or send "check engine light."

`obd_ports` lists serial ports and highlights names that look like common USB serial chips. `obd_read` connects, reads codes and a short live set, then closes the port. `obd_explain` uses the notes in `rescue_agent/tools_obd.py` for common codes and a generic family description for the rest.

## Deliberate omissions

There is no clear-codes command, no control-unit programming, and no raw network injection. A code description is a starting point for inspection. It is not permission to replace a part.

Manufacturer-specific codes (the second character is 1 or 3, such as `P1310`) need that maker's service information. The stick says so instead of guessing a part.
