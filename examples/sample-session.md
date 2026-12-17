# Sample session

The model is down, so the agent runs the checklist itself.

Person: My computer will not boot.

Agent: The local model is not running, so this is a direct read-only checklist.

- host_summary: Windows or Linux version and RAM size, including the measured byte count.
- list_disks: the disk and volume records, not only the label "disk list".
- memory_summary: a reminder that Memtest runs from the boot menu, plus the size reading.
- filesystem_usage: free space figures.
- kernel_log: recent error events, or a note that the log needed administrator rights.
- repair_tools_present: whether smartctl, fsck, and chkdsk were found in a system directory.

A repair is not started. In guided mode the model can propose `filesystem_check` or `filesystem_repair` for an unmounted volume that is not the rescue stick. The screen waits until the person types that volume's disk id.
