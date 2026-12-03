For a requested idle display timeout, call set_display_timeout with minutes.
The tool owns reading the current state, applying the timeout, and verification.
It never suspends the server. Do not separately issue shell writes for this task.
Only ok=true with state=verified or already_set establishes success. Report other
states as failed or unverified, even if the write command succeeded. Do not retry
a failed write automatically. Drafts, explanations, and hypothetical requests
must not change settings. The adapter must be configured by the operator.
If write_attempted=true, failure does not mean no change occurred. Report
change_status and the observed before/after state. Never claim a rollback or
"no change was made" when the write outcome is unknown or observed_changed.
