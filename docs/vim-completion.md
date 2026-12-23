# Vim completion anywhere

Install once for your account, from this checkout:

```sh
python3 scripts/install-vim-completion.py
```

Then open `vim file.py` (or `vi` when it is Vim) from any directory, including
F10. No BopBop session or `:source` command is needed. This installs a native
package at `~/.vim/pack/bopbop/start/bopbop-completion`; it does not edit `.vimrc`.
Existing Vim sessions can run `:packadd bopbop-completion`, then `:BopCompleteOn`.
Other accounts, remote machines, `vim -u NONE`, and Neovim are separate installs.

Requirements: Python 3, full Vim with jobs, channels, timers and virtual text
properties, and running local Ollama with `qwen2.5-coder:1.5b-base` already pulled.
Opening a file makes no model request. Automatic suggestions start **OFF**.

## Use it

**Press `i` first: these keys work in Insert mode.**

| Keys | Action |
| --- | --- |
| Ctrl-X, then Ctrl-U | Request a suggestion now |
| Ctrl-G, then lowercase a | Toggle automatic suggestions for this buffer |
| Ctrl-Y | Accept the whole gray suggestion, including multiple lines |
| Ctrl-E | Dismiss; suppress another suggestion for the unchanged current line |

The Vim status line shows these controls. Gray text is only a preview; it is not
saved until accepted. Editing or moving clears stale previews. An explicit
request retries after dismissal. Automatic mode requests after a 150 ms typing
pause, rather than repeatedly while idle. Escape leaves Insert mode; `:wq`
saves and quits normally. Normal Vim yank/paste and tmux selection still work.
F8 can include visible ghost text when explicitly capturing the shell screen.

`:BopCompleteStatus` shows the last request result. `:BopCompleteOff` disables
completion for this buffer and restores its controls/status line;
`:BopCompleteOn` enables it again. `:BopCompleteAuto` also toggles automatic mode.
Setting `let g:bop_completion_enabled = 0` in your own vimrc disables package
activation globally.

## Update or remove

Rerun the installation command after source updates, then reopen Vim.
To remove the installed package:

```sh
python3 scripts/install-vim-completion.py --uninstall
```

The installer refuses to overwrite or remove locally edited package files.
Repository refresh does not update an installed Vim package.

## Model and resource use

The independent completion request sends only bounded current-buffer prefix and
suffix to local Ollama, with a 2,048-token context and up to 64 output tokens.
It does not attach the file to chat. `BOP_COMPLETION_URL` overrides the local
endpoint. The current character caps are not exact token accounting. Previews
are limited to 12 lines; mid-line multiline previews show the existing suffix
on the original line, although acceptance moves it to the correct final line.

Both completion and chat use the same Ollama service and can share GPU memory
and compute. Placement depends on free VRAM and context size; CPU fallback is
possible. Use `ollama ps` to inspect current placement. A fully GPU-resident
completion model measured about 1.10 GB; earlier GPT-OSS at 16K context measured
12.75 GB. These are measurements, not guaranteed memory requirements.
The helper requests five-minute residency after use; idle residency consumes
memory without continuously generating tokens. See the
[research report](research/code-completion/report.md) for measurements and limits.
