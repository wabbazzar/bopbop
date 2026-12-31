# Household terminal

The household header offers the operator a Terminal shortcut. The private web app
opens in a full-height frame inside the household page. The back arrow in
the pane header returns to chat. On phones the bottom-right menu opens
Sessions. From Sessions, tap **BopBop** to return to chat. The private origin
owns all terminal data and input. Anyone operating it has a real shell with the desktop user's
privileges. Its service must stay off the public origin.

## Operation

When you open Terminal, Chat dims while it connects. The workspace or
unlock prompt fades in over the previous screen. Back cancels the launch
even while the connection is starting. The session list and pane are
usable as soon as they appear. Reduced motion skips the fades.

Open the shortcut within the owner account on a connected Tailscale device.
By default, choose Unlock with passkey and register the owner passkey within
90 seconds of launch. Reopen the shortcut if the first launch expired.
A synced passkey can be used on another device. Terminal Lock revokes all
terminal browser sessions. Signing out of the owner account on the public
site sends a revocation through a file timestamp. Each browser session lasts up to 12 hours.
Activity, reconnects and service restarts leave that deadline unchanged.
If the embedded browser loses its local storage, reopen Terminal from the
same household login. The private service can restore the device proof
while the original session cookie is valid. A lock, sign-out, host reboot,
explicit service stop or loss of that cookie requires another unlock.
A separate browser or standalone tab can have different storage.
Use **Retry connection** after a network error to reuse the current session.

### Household login without a passkey

Set `TERM_AUTH=household` on the private Terminal service to use the
signed-in household owner and Tailscale owner identity without WebAuthn.
Anyone with both can operate the shell. Terminal exchanges a fresh 90-second
launch grant for a private session automatically. Used grants cannot be
replayed. Browser storage loss requires opening the shortcut again.
Lock revokes active sessions and outstanding grants. A signed-in owner can
launch again immediately. Sign out of BopBop to end household access.
A standalone browser with no valid session must start from BopBop.
Removing the setting restores passkey verification. Changing modes
invalidates saved Terminal sessions and leaves enrolled credentials intact.

- Select a pane or create a named session for BopBop CLI, Claude, Codex, an
  installed Ollama model or the shell. **BopBop CLI** launches this checkout's
  `bin/bopbop local` in the selected project and uses the operator's CLI
  settings. **Local model** runs the selected model directly through Ollama.
  The launcher uses the installed CLI's normal permissions.
- In **New session**, leave **Project** at **Home** or type part of a
  directory name. Names starting with your text appear first. Tap a match
  or use ↑ and ↓ followed by Enter. Spaces, capitals and punctuation from
  dictation or swipe typing are ignored. If you leave the field with text
  that fits one project, the field changes to its name. Otherwise the list
  stays open and says what to do. Then enter a session name and choose
  **Start session**. Suggestions come from the direct subdirectories of
  the code directory. The browser filters the list locally.
- After a session ends, BopBop pops up in the workspace or above Sessions
  on your phone. Tap BopBop or focus the character and press Enter or Space
  for a grin. With reduced motion enabled the face changes without bouncing.
  Detaching leaves the session running.
- Tap the terminal to type directly into the running program. The **/** and
  **$** buttons type one character at the cursor without pressing Return.
  **↑** and **↓** send arrow keys without opening the keyboard. Use them
  for agent menus or prompt history. On phones, the other shortcuts appear
  with the onscreen keyboard. Tap **⇧←** beside the horizontal arrows
  to send Shift+Left when an agent asks a question. The running program
  decides how to handle it. The shortcut never presses Enter.
- Press **Ctrl+Shift+Space** in Terminal to open or resume **Draft**.
  Press **Esc** in Draft to return to the terminal and keep your edits.
  When typing directly in the terminal, Esc still goes to the running program.
- Open **Draft** for dictation, multiline editing or paste review. Use the
  iPhone keyboard mic or Wispr here so replacements stay editable until
  insertion. Terminal never requests microphone access. Tap the terminal
  or minimize the draft to return to direct typing. A dot on **Draft** indicates
  text or attachments waiting in this pane. Direct Enter leaves them alone.
- If you start dictating directly in the terminal on a phone, a replacement
  or several characters arriving together will open **Draft**. Review the
  latest wording there, then tap **Insert** or **Send**. A keyboard suggestion
  can also open Draft. Single keystrokes go straight to the terminal, so
  open Draft first if your keyboard dictates one character at a time.
- Pasting text into the terminal or adding files opens Draft. Paste, drop
  or choose multiple files, together or one after another. The strip above
  Draft shows their count and order. Scroll across the
  previews and tap × to remove an individual file. Insert and Send wait
  for every attachment to finish preparing. If a transfer fails, check
  Artifacts for any files already uploaded. The terminal receives the paths
  together in one paste after every transfer succeeds.
- In Draft, Send and Enter submit the draft. Shift+Enter adds a newline.
  Insert pastes without pressing Return. Both actions paste at the current
  terminal cursor, preserving text already typed there. The draft closes
  after insertion. Multiline pastes require
  confirmation because a shell can execute pasted lines. Swipe down on the
  terminal to see earlier messages. History also scrolls up. Back to live
  returns to current output.
- A desktop wheel notch scrolls 12 lines of shell history or sends four
  wheel events to a mouse-aware application. Trackpads accumulate small
  movements. For continuous scrolling, hold the middle mouse button in
  Terminal and move above or below the marker. Keep the pointer close for fine
  adjustments. Pull farther away to accelerate through long histories.
  Return to the marker to pause or release to stop.
- Tap **⇄** (Swap panes) beside **Draft** to return to the last pane you
  used. Tap again to switch back. On first use or if that pane has closed,
  the button picks the next live pane. It dims when there is no other pane.
  On desktop, hover to see the destination. A pending draft still asks for
  confirmation. Reloading or locking clears the swap history.
- Swipe quickly left across the terminal for the next live pane or right
  for the previous one. The title bar also accepts sideways swipes. The
  cycle includes unpinned panes and wraps around. It keeps the list order
  from when you selected a pane so activity updates don't move your place.
- To copy visible terminal output on a phone, hold a word and drag across
  lines, or make a short or slow drag. Adjust the handles and tap **Copy**.
  **Cancel** clears the highlight. If the browser blocks clipboard access,
  use the phone's Copy command on the selected text in the dialog.
- Tap the chain in the header for HTTP and HTTPS links in the active
  terminal buffer. Scroll to an older response first if needed. Clicking a
  detected URL or terminal hyperlink also previews its destination. Check
  the full address and tap it to open a separate tab. The list is temporary
  and clears on disconnect.
- The tab icon turns amber when the selected pane reports work. Native
  BopBop turns, console suggestions and tool calls report their worker PID
  through the pane-local tmux option `@bopbop_worker`. Other agents depend on
  registry hooks. Unknown status leaves the normal icon in place. Terminal
  checks the roster while a pane is selected, including when the PTY pauses in
  a background tab. Short operations can finish between checks.
- The terminal requests a fresh grid on attach, rotation, keyboard and
  text-size changes. With the default latest-client sizing policy the
  desktop shares the phone grid until the phone disconnects.
  Choosing another active window or pane can also change the desktop view.
  Detach closes only the browser client. The menu offers rename and a
  separate End session action with exact session-name confirmation.
- The last pane ID and pins are local preferences. Reload, return to foreground
  and network recovery trigger a fresh PTY and redraw. One BopBop writer per
  pane is permitted. A second device must confirm a takeover. Input is never
  replayed. If delivery was uncertain, check the last command.
- Direct image paste creates a re-encoded PNG. Other files use generated
  transfer paths with a restricted suffix. Only the path enters the CLI.
  Claude and Codex get an instruction to read the file. Their own policies
  apply once submitted. A shell receives the path as text. Transfer copies
  expire after 24 hours independently of the private library.

## Private artifacts

Use **Artifacts → Include private** in [household chat](pwa.md#artifacts),
or open **Artifacts** from the Terminal session list. The plus button in
a pane also opens recent and saved files. The combined feed runs inside
the private origin after authentication. It can request the signed-in
member's files over a dedicated browser channel. Opening it does not attach
a tmux client. Standalone Terminal only lists private files.

Choose **Attach to chat** from the combined view to stage a file in the
household composer. Send creates a household copy. Choose **Attach to
terminal** while using a pane to stage it there. Insert or Send records a
private copy, associated with the project directory and foreground command.
Neither action uses the tmux session name for storage. Starred files are
retained. Recent follows the same 30-day policy as household chat. The
private library holds up to 3,000 files or 4 GiB, with a 64 MiB file limit.
Direct image paste accepts up to 20 MiB before normalization.

A local agent can publish selected deliverables in a group from its project:

```sh
bopbop artifact publish --title "Layout comparison" before.png after.png
bopbop artifact list
```

Use `--agent` or `--project` to override the inferred source. No files are
collected from a working tree automatically. The default library is
`~/.local/state/bop-terminal/artifacts`. When using a custom path, set
`BOPBOP_ARTIFACTS` to the same absolute path for CLI, Terminal and Signal.

Optional personal connectors operate on new files only. Keep all of these
settings off the public web worker.

- Set `BOPBOP_ARTIFACTS` explicitly on the Signal service to copy downloaded
  Note to Self attachments. Other senders are excluded. Set `TERM_SIGNAL_ENV`
  on Terminal to the private file with `SIGNAL_ACCOUNT` and a loopback
  `SIGNAL_HTTP_URL` for delivery to Note to Self.
- Set `TERM_MEMOS_DB` and numeric `TERM_MEMOS_OWNER` on Terminal for read-only
  local Memos import. This adapter expects the resource table with inline blobs
  and a normal parent memo from that creator. First start records the current
  ID. Subsequent sweeps collect new attachments every minute. Memo text and
  existing attachments stay in Memos.
- Set `TERM_MEMOS_UPLOAD` to a trusted executable accepting
  `FILE -m CAPTION --visibility PRIVATE`. Choose a destination under
  **Details & actions** and confirm to send a copy. A chat file first gets
  a private copy. Deleting an artifact doesn't delete external copies.
  Test with isolated stand-ins before enabling delivery.

## Button usage

Set `BOPBOP_BUTTON_USAGE=1` on the private user service to enable
**Sessions → Heat map** after unlock. With household usage and the Terminal
shortcut enabled, **Settings → Heat maps → Terminal** opens the same report
inside the private frame without listing panes or connecting a tmux client.
The private service reads the shared
`src/lib/controls.json` catalog and stores its own `buttons.db` in its state
directory. Exclude that file from backups. Housekeeping checks for the
completed week at startup and each Central date change. The
[weekly review](pwa.md#button-usage-and-weekly-reviews) stays on the private
origin even when Terminal is embedded in chat.

The private service combines usage from all authorized browsers by screen
width. Use the screen picker to inspect Terminal, Draft, Sessions, New session,
Manage, Output, Attach, Artifacts and File viewer. The phone map shows
the eight fixed controls below two rows of keyboard shortcuts. The wide
map shows the session list on the left and Sessions in the header. The map uses placeholders for
the pane and output. Tapping a key in the map inspects its counts without
typing anything. See [map controls and colors](pwa.md#button-usage-and-weekly-reviews).

The **/** and **$** buttons count as shortcut presses. **⇧←** has its
own count separate from **←**. The tracker never examines the following
keystrokes. Insert and Send count a leading slash
command in a text-only draft once at insertion. A count does not establish
that the foreground application ran it.
Direct input, raw terminal traffic, shell history, pane names, native CLI
sessions and command arguments are outside the tracker.

## Deployment

For an existing installation use the [isolated release procedure](development.md#private-terminal-releases).
It builds a specific commit, runs the disposable fixture and switches the
service and session registry together. Rebuilding in a development checkout
does not update an isolated installation. The steps below describe initial
setup and the requirements for the build and service. Keep the generated
`.br` and `.gz` files beside the main script and stylesheet so the server
can send smaller downloads to browsers that accept compression.

1. Run `npm ci` at the repository root for shared previews. Terminal needs
   Python 3.14 or later for partitioned cookies in the embedded view. In
   `server/terminal`, install `requirements.txt` in the operator's dedicated
   virtual environment, then run `npm ci` and `npm run build`. The main project
   supplies Playwright. Run fixture.py using that environment. It starts a
   temporary loopback TLS site, a separate tmux server and a virtual passkey.
   Keep the test fixture out of service units. After changing control IDs,
   restart the Terminal service to load the new catalog alongside the UI.
   The server rejects an entire usage batch if it includes an unknown ID.
2. Install the user unit from templates/household/bop-terminal.service.
   Set TERM_LOGIN to the exact permitted Tailscale user login, TERM_ORIGIN
   to the HTTPS Serve origin including port, TERM_PARENT to the exact HTTPS
   household origin without a trailing slash, and PATH to the operator's tmux,
   agent CLI and system directories in the private site file. Adjust paths in
   the unit to the installation. Keep the private `RuntimeDirectory`,
   `RuntimeDirectoryMode=0700`, `RuntimeDirectoryPreserve=restart` and
   `TERM_SESSIONS` together for restart recovery. This temporary directory
   holds session hashes and deadlines bound to the owner, origins and passkey.
   Omit `TERM_SESSIONS` for memory-only sessions. Use a root-owned tailscaled Serve proxy
   forwarding directly to the private UNIX socket. Verify the forwarded host
   and identity. Restrict tailnet reachability separately where appropriate.
3. Install the tmpfiles template terminal-run.conf with the operator group.
   Run systemd-tmpfiles to create the launch directory. Install terminal-web.conf
   as a drop-in for the public web service. Its environment file contains
   TERM_OWNER (household account), TERM_ORIGIN and TERM_GRANTS. Only the
   public worker writes launch markers. The private worker checks their stat
   information. A launch URL uses a fragment and no reusable session token.
4. Install the household Python dependencies including Pillow. Update both
   web and bridge and the Caddy fragment together. Restart the public workers,
   validate and reload Caddy. Enable the private user unit after installing
   its environment and verifying the intended tmux socket.
5. For lost-passkey recovery, the desktop operator stops the private service,
   moves the passkey record out of the state directory and restarts. Enroll
   again from the household owner account. The record contains the credential
   ID, public key and signature counter. No private passkey material is kept.

## Embedded terminal

Only /inside admits the configured parent under frame-ancestors. The root
document denies framing. The household shell permits only the private
origin in frame-src. The shell checks the frame source and origin before accepting readiness
or activity messages. After readiness it subscribes to a working or idle
signal for the selected pane. Pane names, commands and output stay inside
the frame. The embedded passkey flow uses a Secure, HttpOnly, partitioned
cookie and a device proof. [WebKit can discard embedded local storage](https://webkit.org/tracking-prevention/).
At unlock, Terminal records a hash of the household login binding in the
validated launch grant. To replace a missing proof, the private frame must
present both its original cookie and a fresh grant from that login through
the owner-only Tailscale gateway. A grant expires after 90 seconds and can
restore the proof once. Recovery rotates the proof, leaves both expiry
clocks intact and sends no private credentials to the parent.
An expired WebSocket ticket triggers a new handshake.
A browser without embedded authentication can open the standalone terminal
from the unlock screen. Allow access to the local network when prompted.

Chat sizes the frame before Terminal measures the pane. The embedded
Terminal sends its ready signal when the session list, login prompt or
error is available. Chat crossfades the frame over its loading controls
for 300ms. A restored pane fades in on the first burst of terminal
output, even when it arrives later. Input never waits for the effect.

The disposable fixture exercises a separate parent site, passkey unlock,
session restoration and revocation, the dedicated heat map, a shared
212-column client, WebKit text zoom and rotation, shell copy mode,
and native wheel input for a mouse-aware alternate-screen program.

## Design review

For a phone switching among projects, keep the active destination and live
status directly above an uninterrupted terminal, with insertion and execution
under separate fingers. A terminal prompt mark identifies the private
surface. The system font carries the 19px section headings and 14–16px
controls. Monospace carries the PTY and keys, with a 9–24px terminal range.
Midnight #101225 is the work surface, slate #1b1e37 groups controls,
snow #f2f2ff is primary text, lavender #b6adff marks actions, mint #74e4bc
shows a live connection and amber #ffc781 marks intervention. Controls use
a 44px minimum height and 12px radius except for the compact keyboard
shortcuts. The phone row has eight equal columns for Attach, /, $, ↑, ↓,
Draft, Swap panes and Sessions. With the keyboard open all three rows use 30px keys
with 3px gaps. Enter, Prefix and Shift+Left span two columns. Left and Right align above Up
and Down, followed by Shift+Left and History. At 1024px of available pane width the controls
fit on one line.
Pane switching and keyboard controls respond without transition delays.

The desktop sidebar becomes a separate session view below 741px. Browser
checks covered 1350 × 850, 390 × 844 and 320 × 568. The fixture
exercises Chromium WebAuthn and reuses the temporary session in WebKit for
direct input and reload. A new browser session checks the same symbol
presses in the server report. Both browsers simulate growing and corrected
dictation starting in the terminal. The fixture checks outgoing input and
tmux for a single final paste, then checks ordinary typing. Tests also cover
keyboard height changes, a wrapped web link and an isolated destination tab. Physical iPhone
dictation, passkey enrollment and Wi-Fi to cellular transitions require
device testing.
