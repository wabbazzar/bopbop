# Household terminal

The household header offers the operator a Terminal shortcut. The private web app
opens in a full-height frame inside the household page. BopBop at the
top returns to chat. The private origin owns all terminal data and input. Anyone operating it has a real shell with the desktop user's
privileges. Its service must stay off the public origin.

## Operation

Open the shortcut within the owner account on a connected Tailscale device.
On first use choose Unlock with passkey and register the owner passkey within
90 seconds of launch. Reopen the shortcut if the first launch expired.
A synced passkey can be used on another device. Terminal Lock revokes all
terminal browser sessions. Signing out of the owner account on the public
site sends a revocation through a file timestamp. Sessions expire in 12 hours
or when the terminal daemon restarts.

- Select a pane or create a named session for Claude, Codex, an installed
  Ollama model or the shell. Projects are direct subdirectories of the code
  directory or Home. The launcher uses the installed CLI's normal permissions.
- On touch screens, tap the terminal or Message to type or dictate. Use
  the iPhone keyboard mic or Wispr in this field. The keyboard can revise
  text until you send it. Terminal never requests microphone access.
  Tap >_ for direct keystrokes such as single-letter agent responses.
  Tap Message to return to drafting. Desktop terminals still accept direct
  input. On phones the shortcuts appear with the onscreen keyboard.
- The message field stages text and one image at a time. Send and Enter
  submit the draft. Shift+Enter adds a
  newline. Insert pastes without pressing Return. Multiline pastes require
  confirmation because a shell can execute pasted lines. Swipe down on the
  terminal to see earlier messages. History also scrolls up. Back to live
  returns to current output. Swipe the title bar to move among pins.
- Tap the chain in the header for HTTP and HTTPS links in the active
  terminal buffer. Scroll to an older response first if needed. Clicking a
  detected URL or terminal hyperlink also previews its destination. Check
  the full address and tap it to open a separate tab. The list is temporary
  and clears on disconnect.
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
- The terminal re-encodes uploaded images as PNG with a random name in the
  operator's private state directory. A sweep every five minutes removes files
  older than 24 hours while the service runs. The selected CLI receives a file
  path. Claude and Codex get an instruction to read it. Their own policies and
  provider retention apply once submitted. Gemma 3 supports images locally.
  A shell receives the path as text. Other models may lack vision.
- Regular household chat separately supports paste and file selection. It sends
  an authentication-checked JPEG to the local Gemma 3 model for one turn.
  The text and response enter ordinary history. No image file is created by
  the household app. Caddy and Flask raise the body limit only for /api/vision.

## Deployment

1. In server/terminal install requirements.txt in the operator's dedicated
   virtual environment, run npm ci and npm run build. The main project
   supplies Playwright. Run fixture.py using that environment. It starts a
   temporary loopback TLS site, a separate tmux server and a virtual passkey.
   Keep the test fixture out of service units.
2. Install the user unit from templates/household/bop-terminal.service.
   Set TERM_LOGIN to the exact permitted Tailscale user login, TERM_ORIGIN
   to the HTTPS Serve origin including port, TERM_PARENT to the exact HTTPS
   household origin without a trailing slash, and PATH to the operator's tmux,
   agent CLI and system directories in the private site file. Adjust paths in
   the unit to the installation. Use a root-owned tailscaled Serve proxy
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
origin in frame-src. The only message from the frame is a readiness signal
whose source and origin the shell validates. The embedded passkey flow uses
a Secure, HttpOnly, partitioned cookie and the existing device proof. A
browser without embedded authentication can open the standalone terminal
from the unlock screen. Allow access to the local network when prompted.

The disposable fixture exercises a separate parent site, passkey unlock,
shared 212-column client, WebKit text zoom and rotation, shell copy mode,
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
shortcuts. The 14 shortcuts fit in two 24px rows with 4px total spacing.
No animated transitions are needed.

The desktop sidebar becomes a separate session view below 741px. Browser
checks covered 1350 × 850, 390 × 844 and 320 × 568. The narrowest view
revealed wrapping in the message hint, which was shortened. The fixture
exercises Chromium WebAuthn and reuses the temporary session in WebKit for
input and reload. Tests also simulate keyboard height changes, replacement
text, a wrapped web link and an isolated destination tab. Physical iPhone
dictation, passkey enrollment and Wi-Fi to cellular transitions require
device testing.
