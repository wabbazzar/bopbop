# Verified display timeout

`set_display_timeout(minutes)` reads the current display timeout, writes only if
needed, and reads again to verify the timeout and that suspension stays disabled.
It uses the normal BopBop pack protocol; it does not require a new chat mode.

This pack needs an **operator-provided display adapter**. It does not guess a
window manager, desktop session, router, or OS command. No machine adapter is
included or enabled automatically. Tests use isolated stateful adapters, not the
host's display settings.

## Adapter contract

Set `BOPBOP_DISPLAY_ADAPTER` to an absolute executable path in the installed user
environment. The pack invokes an argument list, without a shell:

- `ADAPTER read`: emit one JSON object with integer `off_after_seconds` (zero or
  greater) and boolean `suspend`. Read the actual current configuration, not a
  cached acknowledgement of a previous write.
- `ADAPTER apply SECONDS`: apply only the display timeout; emit `{"ok":true}` only
  when the write is accepted. Do not change suspension or reboot the machine.
- Exit nonzero for errors. Each invocation has a four-second deadline and a
  4,096-byte stdout/stderr cap. Diagnostics on stderr are not sent to the model.
  Adapter descendants remain in the registry-owned process group for cleanup.

The adapter is trusted local code running with the user's permissions. It must
supply truthful readings and avoid unrelated changes. These checks are not a
sandbox, a lock against other administrators, or an atomic transaction.

## Use

After implementing and independently testing the appropriate adapter:

```sh
bopbop pack install /path/to/bopbop/packs/display-settings
BOPBOP_DISPLAY_ADAPTER=/absolute/path/to/adapter \
  bopbop local --packs display-settings
```

A requested timeout must be an integer from 1 to 1,440 minutes. Requests to draft
instructions or discuss hypothetical changes must not invoke the tool.

## Result semantics

| State | Meaning |
| --- | --- |
| `verified` | Write accepted; readback matches and suspension is disabled. |
| `already_set` | Initial read already matches; no write attempted. |
| `read_failed` | Cannot establish initial state; no write attempted. |
| `precondition_failed` | Suspension is already enabled; no write attempted. |
| `write_failed` | Write failed or acknowledgement was invalid; effects may be unknown. |
| `verification_failed` | Write accepted but readback failed, mismatched, or showed suspension. |
| `invalid_request` / `unavailable` | Invalid input or missing adapter; no write attempted. |

`ok` is true only for `verified` or `already_set`. Results include
`write_attempted`, `change_status`, and `rollback_attempted`, with observed
`before` and `after` when available. A failed verification does **not** mean
nothing changed. No automatic retry or rollback is performed. Rollback could
overwrite someone else's concurrent change, so this tool reports the actual
observations instead. It performs at most one write per invocation; it cannot
prevent the model or another process from making a separate later invocation.
