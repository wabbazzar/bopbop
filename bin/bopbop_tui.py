"""Optional managed terminal. Engine work lives in a cancellable child process.

Only this module imports prompt_toolkit. No UI state is written to disk.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import shlex
import subprocess
import shutil
from prompt_toolkit.utils import get_cwidth

from prompt_toolkit import Application
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.document import Document
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import ANSI
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.key_binding.bindings.scroll import (
    scroll_half_page_down, scroll_half_page_up, scroll_forward, scroll_backward,
)
from prompt_toolkit.layout import (Layout, HSplit, VSplit, Window, FloatContainer, Float,
                                   ConditionalContainer, DynamicContainer, Dimension)
from prompt_toolkit.layout.controls import BufferControl, FormattedTextControl
from prompt_toolkit.styles import Style
from prompt_toolkit.lexers import Lexer
from prompt_toolkit.mouse_events import MouseEventType
from prompt_toolkit.widgets import TextArea, SearchToolbar

from bopbop_tool_ui import (argument_focus, call_help_lines, call_tool_name,
                            clip_text, command_matches, example_arguments, find_tool, reference_lines, safe_text,
                            tool_entries)
from bopbop_inspector import (InspectorStore, Snapshot, request_snapshot, result_snapshot,
                              file_snapshot, attachment_block)
from bopbop_worker import TurnWorker
from bopbop_shell import ShellPane, ensure_tmux

UI_COMMANDS = {
    '/refresh': 'Reload BopBop code; preserve chat, draft, and shell',
    '/terminal': 'Open the persistent shell side pane (F10)',
    '/editor': 'Open the shell side pane (same as F10)',
    '/inspect': 'Show docs TOOL, result, context, file PATH, or diff PATH',
    '/attach': 'Attach inspector body lines: /attach 1:20',
    '/detach': 'Clear pending evidence attachments',
    '/pane': 'Hide/reopen shell, or toggle inspector (F9)',
    '/pin': 'Keep the current inspector snapshot (F7)',
}


class InspectorLexer(Lexer):
    def lex_document(self, document):
        def line(index):
            text = document.lines[index]
            parts = re.split(r'("(?:[^"\\]|\\.)*"|\b(?:true|false|null|\d+)\b)', text)
            return [('class:tool' if part.startswith('"') else 'class:brand' if
                     re.fullmatch(r'true|false|null|\d+', part) else '', part) for part in parts]
        return line


class TranscriptLexer(Lexer):
    def lex_document(self, document):
        def line(index):
            text = document.lines[index]
            stripped = text.strip()
            style = ('brand' if stripped.startswith(('›', '◇', '└')) else
                     'answer' if stripped.startswith('◆ answer') else
                     'tool' if stripped.startswith(('├', '◆')) else
                     'muted' if stripped.startswith(('│', 'tokens', 'timing', 'stream', 'context')) else '')
            return [('class:' + style if style else '', text)]
        return line


STYLE = Style.from_dict({
    '': '#e6eaf0 bg:#141b24',
    'brand': '#78becb bold', 'muted': '#82909d', 'rule': '#344350',
    'selected': '#141b24 bg:#78becb bold', 'tool': '#dfbe83 bold',
    'menu': 'bg:#202b38', 'status': '#82909d', 'input': '#e6eaf0',
    'search': '#dfbe83', 'text-area': '#e6eaf0', 'answer': '#9dccad bold',
})


class TerminalUI:
    def __init__(self, engine, args, runtime, messages, session, *, input=None, output=None):
        self.engine, self.args, self.runtime = engine, args, runtime
        self.messages, self.session = messages, session
        self.args.workspace = args.workspace.expanduser().resolve()
        self.display = engine.Display(engine.use_color(args.color))
        self.history, self.history_edits, self.history_index = [], {}, 0
        self.selected = 0
        self.hidden = False
        self.expanded = False
        self.help_visible = False
        self.help_offset = 0
        self.last_focus = None
        self.recalled = False
        self.worker = None
        self.refresh_pending = False
        self.refresh_preparing = False
        self.notice = 'Ready'
        self.evicted_lines = 0
        self.store = InspectorStore()
        self.inspector_visible = args.ui == 'split'
        self.inspector_mode = 'docs'
        self.inspector_id = None
        self.inspector_ratio = .46
        self.attachments = []
        self.inspector_body_start = 0
        self.last_request_id = None
        self.stream_started = False
        self.stream_activity = ''
        self.doc_name = None
        self.file_task = None
        self.pending_tools = {}
        self.shell = ShellPane(self)
        self.docs_picking = False
        self.docs_selected = 0
        self.docs_query = Buffer(on_text_changed=lambda _: self.docs_changed())
        self.docs_input = BufferControl(buffer=self.docs_query)
        self.inspector_search = SearchToolbar()
        self.inspector = TextArea(text='F2 Docs · F3 Result · F4 Context\n'
                                  'Use /inspect file PATH to read a workspace file.\n',
                                  read_only=True, scrollbar=True, focus_on_click=True,
                                  wrap_lines=Condition(lambda: self.inspector_mode != 'file'),
                                  search_field=self.inspector_search, lexer=InspectorLexer())
        self.search = SearchToolbar()
        self.transcript = TextArea(text='Type / for commands. F6 changes focus; Ctrl-R searches a reader.\n',
                                   read_only=True, scrollbar=True, wrap_lines=True, focus_on_click=True,
                                   search_field=self.search, lexer=TranscriptLexer())
        self.draft = Buffer(multiline=False)
        self.draft.on_text_changed += self.changed
        self.draft.on_cursor_position_changed += self.cursor_changed
        self.input_control = BufferControl(buffer=self.draft)
        self.input_window = Window(self.input_control, height=lambda: Dimension.exact(self.prompt_height()), wrap_lines=True,
                                   get_line_prefix=lambda line, wrap: [('class:brand', 'bopbop> ' if line == wrap == 0 else '        ')])
        self.keys = KeyBindings()
        self.bind_keys()
        self.inspector_container = HSplit([
            Window(FormattedTextControl(self.inspector_header), height=1, style='class:menu'),
            ConditionalContainer(HSplit([
                Window(self.docs_input, height=1, get_line_prefix=lambda *args: [('class:brand', 'Find tool: ')]),
                Window(FormattedTextControl(self.docs_choices), height=7),
                Window(FormattedTextControl('↑↓ choose · Enter documentation · Esc back'), height=1),
            ]), filter=Condition(lambda: self.docs_picking)),
            self.inspector, self.inspector_search,
            Window(FormattedTextControl(lambda: [('class:muted',
                ' a ask · F7 pin · F8 attach · F2 choose tool')]), height=1),
        ])
        self.split = VSplit([self.transcript, Window(width=1, char='│', style='class:rule'),
                             HSplit([self.inspector_container], width=self.pane_width)])
        self.body = DynamicContainer(self.body_layout)
        self.root = FloatContainer(HSplit([
            Window(FormattedTextControl(self.header), height=1),
            Window(FormattedTextControl(lambda: [('class:muted', '\n'.join(self.key_guide_lines()))]),
                   height=lambda: len(self.key_guide_lines())), self.body,
            self.search, Window(height=1, char='─', style='class:rule'),
            self.input_window, Window(FormattedTextControl(self.footer), height=1),
        ]), floats=[Float(left=0, right=0, bottom=3, height=self.popup_height,
                         content=ConditionalContainer(Window(
                             FormattedTextControl(self.popup_text), style='class:menu',
                             wrap_lines=False), filter=Condition(lambda: self.popup_height() > 0)))])
        self.app = Application(layout=Layout(self.root, focused_element=self.input_control),
                               key_bindings=self.keys, full_screen=True, mouse_support=True,
                               style=STYLE if self.display.color else Style.from_dict({}),
                               input=input, output=output, refresh_interval=.1,
                               before_render=self.before_render)
        self.app.ttimeoutlen = .05
        self.app.timeoutlen = .3
        self.bind_reader_mouse(self.transcript)
        self.bind_reader_mouse(self.inspector)

    def bind_reader_mouse(self, reader):
        original = reader.control.mouse_handler
        def handle(event):
            # BufferControl focuses on mouse-up by default; focus first so the
            # first drag in a reader can select text immediately.
            if event.event_type == MouseEventType.MOUSE_DOWN:
                self.app.layout.focus(reader)
            result = original(event)
            if event.event_type == MouseEventType.MOUSE_UP and reader.buffer.selection_state:
                self.copy_reader(reader, selected_only=True)
            return result
        reader.control.mouse_handler = handle

    def clipboard_write(self, value):
        data = value.encode('utf-8')
        if os.environ.get('WAYLAND_DISPLAY') and shutil.which('wl-copy'):
            command = ['wl-copy']
        elif os.environ.get('DISPLAY') and shutil.which('xclip'):
            command = ['xclip', '-selection', 'clipboard', '-i']
        elif shutil.which('pbcopy'):
            command = ['pbcopy']
        else:
            # OSC 52 works in many local and remote terminals, including tmux
            # when clipboard passthrough is enabled.
            if len(data) > 100000:
                raise ValueError('Selection is too large for terminal clipboard; select fewer lines')
            self.app.output.write_raw('\x1b]52;c;' + base64.b64encode(data).decode('ascii') + '\x07')
            self.app.output.flush()
            return 'sent to terminal clipboard'
        subprocess.run(command, input=data, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=2, check=True)
        return 'copied to system clipboard'

    def copy_reader(self, reader, selected_only=False):
        doc = reader.buffer.document
        if doc.selection:
            start, end = doc.selection_range()
            value = doc.text[start:end]
        elif selected_only:
            return
        else:
            value = doc.current_line
        if not value:
            return
        try:
            destination = self.clipboard_write(value)
            self.notice = f'{len(value.encode()):,} bytes {destination}'
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            self.notice = f'Copy failed: {exc}'

    def pane_width(self):
        return Dimension.exact(int(self.app.output.get_size().columns * self.inspector_ratio))

    def before_render(self, app):
        self.root.floats[0].bottom = self.prompt_height() + 2
        if (self.inspector_visible and app.output.get_size().columns < 100
                and app.layout.has_focus(self.transcript)):
            app.layout.focus(self.inspector)

    def body_layout(self):
        if not self.inspector_visible:
            return self.transcript
        if self.shell.pane and not self.shell.parked:
            return self.inspector_container
        app = getattr(self, 'app', None)
        return self.split if app is None or app.output.get_size().columns >= 100 else self.inspector_container

    def inspector_header(self):
        pin = ' · PINNED' if self.store.pinned else ''
        return [('class:brand', f' {self.inspector_mode.upper()}{pin}  '),
                ('class:muted', 'F2 docs  F3 result  F4 context')]

    def docs_matches(self):
        query = self.docs_query.text.casefold()
        return [d for d, _ in tool_entries(self.runtime)
                if query in (d['name'] + ' ' + d['description']).casefold()]

    def docs_changed(self):
        self.docs_selected = 0

    def docs_choices(self):
        entries = self.docs_matches()
        if not entries:
            return [('class:muted', 'No matching tools')]
        self.docs_selected = min(self.docs_selected, len(entries) - 1)
        start = max(0, self.docs_selected - 6)
        return [(('class:selected' if i == self.docs_selected else 'class:tool'),
                 ('› ' if i == self.docs_selected else '  ') + entry['name'] + '\n')
                for i, entry in enumerate(entries[start:start + 7], start)]

    def choose_docs(self):
        entries = self.docs_matches()
        if entries:
            self.docs_picking = False
            self.show_docs(entries[self.docs_selected]['name'])
            self.app.layout.focus(self.inspector)

    def open_docs_picker(self):
        self.inspector_visible = self.docs_picking = True
        self.inspector_mode = 'docs'
        self.docs_query.reset()
        self.app.layout.focus(self.docs_input)

    def header(self):
        return [('class:brand', ' ● bopbop  '), ('class:muted', f'{self.args.model} · local agent')]

    def key_guide_lines(self):
        labels = ['F1 Help', 'F2 Tools', 'F3 Result', 'F4 Context', 'F5 Chat',
                  'F6 Focus', 'F7 Pin', 'F8 Attach', 'F9 Pane', 'F10 Shell']
        width = self.app.output.get_size().columns if hasattr(self, 'app') else 80
        lines, row = [], ''
        for label in labels:
            candidate = row + ('  ' if row else '') + label
            if len(candidate) > width and row:
                lines.append(row); row = label
            else:
                row = candidate
        return lines + [row]

    def prompt_height(self):
        size = self.app.output.get_size() if hasattr(self, 'app') else None
        width = max(1, (size.columns if size else 80) - 8)
        rows = sum(max(1, (get_cwidth(line) + width) // width) for line in self.draft.text.split('\n'))
        return min(max(1, (size.rows if size else 24) // 3), 6, rows)

    def footer(self):
        if self.app.layout.has_focus(self.inspector) or self.app.layout.has_focus(self.transcript):
            reader = 'Inspector' if self.app.layout.has_focus(self.inspector) else 'Conversation'
            return [('class:status', f' {reader} focused · {self.notice} · drag to copy · y line/selection · Ctrl-D/U scroll · hjkl · Esc input')]
        state = (f'Working {self.worker.elapsed:.1f}s · {self.stream_activity} · Ctrl-C stop'
                 if self.worker else self.notice)
        if self.refresh_pending:
            state = self.notice if not self.worker else 'Refresh queued · waiting for current turn · Ctrl-C cancels turn'
        attachment = f' · {len(self.attachments)} attachments / {sum(a["bytes"] for a in self.attachments)} B' if self.attachments else ''
        retained = f' · {self.store.notice}' if self.store.notice else ''
        return [('class:status', f' {state}{attachment}{retained}  · F6 focus · F9 pane · Ctrl-D quit')]

    def matches(self):
        return command_matches(self.draft.text, (*self.engine.SLASH_COMMANDS, *UI_COMMANDS.items()), self.runtime)

    def active_tool(self):
        return call_tool_name(self.runtime, self.draft.text)

    def changed(self, unused):
        self.selected = 0
        self.hidden = False
        self.recalled = False
        self.cursor_changed(unused)

    def cursor_changed(self, unused):
        focus = (self.active_tool(), argument_focus(self.draft.text, self.draft.cursor_position))
        if focus != self.last_focus:
            self.help_offset = 0
            self.last_focus = focus
        name = self.active_tool()
        if name and name != self.doc_name and self.inspector_mode == 'docs' and not self.store.pinned:
            self.show_docs(name, reveal=False)

    def popup_lines(self):
        if self.help_visible:
            return ['Help · F1 or Esc closes', *self.key_guide_lines(),
                    'Shell: vi filename · F8 attaches screen and returns to chat',
                    'F7 pins a view; F8 adds evidence to your next question.',
                    '/editor or F10 opens shell · F8 attaches visible screen']
        if self.hidden or not self.app.layout.has_focus(self.input_control):
            return []
        width = max(12, self.app.output.get_size().columns - 4)
        name = self.active_tool()
        if name:
            docs = (reference_lines(self.runtime, name, self.display, width) if self.expanded else
                    call_help_lines(self.runtime, name, self.display, width,
                                    self.draft.text, self.draft.cursor_position))
            capacity = max(1, min(self.app.output.get_size().rows - 6, 18 if self.expanded else 8))
            self.help_offset = min(self.help_offset, max(0, len(docs) - capacity))
            return docs[self.help_offset:self.help_offset + capacity] + [
                self.display.ink('F1 full/close · PgUp/PgDn scroll · Esc close', 'muted')]
        found = self.matches()
        if not found or self.recalled:
            return []
        capacity = max(1, min(6, self.app.output.get_size().rows - 6))
        start = max(0, self.selected - capacity + 1)
        rows = [self.display.ink('Commands', 'brand')]
        for index in range(start, min(len(found), start + capacity)):
            name, description = found[index]
            row = f'{"›" if index == self.selected else " "} {name:<20} {safe_text(description)}'
            rows.append(self.display.ink(row, 'selected' if index == self.selected else 'strong'))
        return rows + [self.display.ink('↑↓ select · Tab complete · Enter choose · Esc close', 'muted')]

    def popup_height(self):
        return min(len(self.popup_lines()), max(0, self.app.output.get_size().rows
                   - self.prompt_height() - len(self.key_guide_lines()) - 4))

    def popup_text(self):
        return ANSI('\n'.join('  ' + line for line in self.popup_lines()))

    def append(self, text):
        # Keep terminal controls out of transcript data, including external tool output.
        text = safe_text(re.sub(r'\x1b\[[0-9;]*m', '', text))
        buffer = self.transcript.buffer
        following = not self.app.layout.has_focus(self.transcript)
        combined = buffer.text + text
        if len(combined) > 240000:
            removed = len(combined) - 200000
            self.evicted_lines += combined[:removed].count('\n')
            combined = f'[Older display text evicted; {self.evicted_lines} lines]\n' + combined[removed:]
        cursor = len(combined) if following else min(buffer.cursor_position, len(combined))
        buffer.set_document(Document(combined, cursor), bypass_readonly=True)

    def history_move(self, delta):
        self.history_edits[self.history_index] = (self.draft.text, self.draft.cursor_position)
        self.history_index = max(0, min(len(self.history), self.history_index + delta))
        default = self.history[self.history_index] if self.history_index < len(self.history) else ''
        text, cursor = self.history_edits.get(self.history_index, (default, len(default)))
        self.draft.document = Document(text, cursor)
        self.recalled = True

    def choose(self, submit=False):
        found = self.matches() if not self.hidden and not self.recalled else []
        if found:
            chosen = found[self.selected][0]
            if chosen in {'/call', '/tools'}:
                self.draft.document = Document(chosen + ' ', len(chosen) + 1)
                return
            if chosen.startswith('/call '):
                definition, _ = find_tool(self.runtime, chosen.split()[1])
                chosen += ' ' + json.dumps(example_arguments(definition), ensure_ascii=False)
                self.draft.document = Document(chosen, len(chosen))
                return
            if not submit:
                self.draft.document = Document(chosen, len(chosen))
                return
            self.draft.document = Document(chosen, len(chosen))
        if submit:
            self.submit()

    def submit(self):
        prompt = self.draft.text.strip()
        if not prompt:
            return
        if self.refresh_preparing:
            self.notice = 'Reloading; draft kept'
            return
        if prompt in self.engine.CHAT_EXIT:
            if self.worker:
                self.cancel()
            self.app.exit()
            return
        if prompt == '/refresh':
            self.draft.reset()
            self.request_refresh()
            return
        if self.refresh_pending and prompt != '/help':
            self.notice = 'Refresh queued; draft kept'
            return
        parts = prompt.split(maxsplit=1)
        command = parts[0]
        if (self.worker and command not in UI_COMMANDS and command != '/tools'
                and prompt != '/help'):
            self.notice = 'Still working; draft kept. Ctrl-C stops the active turn.'
            return
        self.history.append(self.draft.text)
        self.history = self.history[-500:]
        self.history_index = len(self.history)
        self.history_edits = {}
        self.draft.reset()
        self.append('\n› ' + prompt + '\n')
        if self.ui_command(prompt):
            return
        if command == '/tools':
            if len(parts) == 1:
                self.append('\n'.join(f'{d["name"]}: {d["description"]}' for d, _ in tool_entries(self.runtime)) + '\n')
            else:
                try:
                    self.show_docs(parts[1])
                except ValueError as exc:
                    self.append(str(exc) + '\n')
            return
        if prompt == '/help':
            self.append('◆ commands\n' + '\n'.join(
                f'  {name:<9} {description}' for name, description in (*self.engine.SLASH_COMMANDS, *UI_COMMANDS.items()))
                + '\n\n◆ shell\n'
                '  F10 or /editor opens a shell. Run vi filename; :wq saves and returns.\n'
                '  F6 switches focus · F9 hides/reopens the shell.\n'
                '  F8 attaches the visible shell screen and returns to chat.\n'
                '◆ inspector\n'
                '  F2 Tools · F3 Result · F4 Context · F5 Chat · F7 pin · F8 attach selected lines\n'
                '  Drag or y copies · Ctrl-Space selects · Alt-Left/Right snapshots\n')
            return
        if prompt == '/reset':
            self.attachments = []
        question = not prompt.startswith('/')
        if prompt.startswith('/call '):
            from bopbop_tool_ui import parse_call
            try:
                question = parse_call(prompt[6:], self.runtime)[2] is not None
            except ValueError:
                question = False
        if question and self.attachments:
            prompt += attachment_block(self.attachments)
            self.append(f'[Attached {len(self.attachments)} selected evidence block(s)]\n')
            self.attachments = []
        self.start_worker(prompt)

    def show_docs(self, name, reveal=True):
        lines = reference_lines(self.runtime, name, self.engine.Display(False), width=76)
        self.doc_name = name
        self.docs_picking = False
        self.select_snapshot(Snapshot('docs', name, '\n'.join(lines),
                                      {'scope': 'Tool-owned documentation; viewing does not execute'}), reveal)

    def select_snapshot(self, item, reveal=True):
        key = self.store.add(item)
        if key:
            self.store.pinned = None
            self.inspector_id = key
            self.inspector_mode = item.kind
            self.inspector_visible |= reveal
            self.render_inspector(force=reveal)
        else:
            self.notice = self.store.notice

    def record_snapshot(self, item):
        key = self.store.add(item)
        if key and not self.store.pinned and self.inspector_mode == item.kind:
            self.inspector_id = key
            self.render_inspector()
        return key

    def render_inspector(self, force=False):
        item = self.store.items.get(self.inspector_id)
        if not item:
            text = f'No {self.inspector_mode} snapshot yet.\n'
            if self.inspector_mode == 'docs': text += 'Use /tools TOOL to open its reference.'
            if self.inspector_mode == 'file': text += 'Use /inspect file PATH or /inspect diff PATH.'
            self.inspector_body_start = 0
        else:
            header = f'{item.title}\n{item.id} · {item.created}\n{item.size:,} bytes · SHA256 {item.digest[:16]}\n'
            meta = item.metadata
            if item.kind == 'result':
                telemetry = meta.get('telemetry', {})
                header += (f'{"OK" if meta.get("ok") else "Incomplete / failed"} · {meta.get("duration_ms", "?")} ms'
                           f' · state {telemetry.get("state") or "unreported"}'
                           f' · truncated {json.dumps(telemetry["truncated"]) if telemetry.get("truncated") is not None else "unreported"}\n')
                header += 'Arguments: ' + safe_text(json.dumps(meta.get('arguments', {}), ensure_ascii=False)) + '\n'
                header += ('No completed result received.\n' if meta.get('complete') is False else
                           'Complete returned tool result; source omissions remain omitted.\n')
            elif item.kind == 'context':
                header += f'Exact outbound JSON · {len(meta.get("removed_messages", []))} messages pruned\n'
                usage = meta.get('usage')
                if isinstance(usage, dict):
                    header += f'Measured tokens: {usage["prompt_tokens"]} in / {usage["output_tokens"]} out · {usage["wall_s"]:.2f}s\n'
                else: header += 'Usage pending; no token estimates.\n'
            elif item.kind == 'file':
                header += f'{meta.get("file_bytes", 0)} file bytes · snapshot only; not attached\n'
                if 'base_commit' in meta: header += 'Base HEAD: ' + meta['base_commit'][:12] + '\n'
            header = safe_text(header) + '\n'
            self.inspector_body_start = header.count('\n')
            lines = item.content().splitlines()
            text = header + '\n'.join(f'{index:4} │ {safe_text(line)}' for index, line in enumerate(lines, 1))
            text += '\n\nSnapshot metadata (not attachment lines)\n' + safe_text(json.dumps(meta, ensure_ascii=False, indent=2))
        if self.store.notice:
            text += '\n\n' + self.store.notice
        self.inspector.buffer.set_document(Document(text, 0), bypass_readonly=True)

    def switch_view(self, kind):
        self.docs_picking = False
        self.inspector_visible = True
        self.inspector_mode = kind
        self.store.pinned = None
        records = self.store.records(kind)
        self.inspector_id = records[-1].id if records else None
        if kind == 'docs' and not records:
            entries = tool_entries(self.runtime)
            if entries:
                self.show_docs(entries[0][0]['name'])
                return
        self.render_inspector(force=True)

    def cycle_snapshot(self, delta):
        records = self.store.records(self.inspector_mode)
        if records:
            ids = [item.id for item in records]
            index = ids.index(self.inspector_id) if self.inspector_id in ids else len(ids) - 1
            self.inspector_id = ids[(index + delta) % len(ids)]
            if self.store.pinned:
                self.store.pinned = self.inspector_id
            self.render_inspector()

    def pin(self):
        self.store.pinned = None if self.store.pinned else self.inspector_id
        self.notice = 'Inspector pinned' if self.store.pinned else 'Inspector follows new snapshots'

    def attach(self, start, end):
        item = self.store.items.get(self.inspector_id)
        if not item:
            raise ValueError('Open a snapshot first')
        attachment = item.attachment(start, end)
        self.add_attachment(attachment)

    def add_attachment(self, attachment):
        if len(self.attachments) >= 8 or sum(x['bytes'] for x in self.attachments) + attachment['bytes'] > 32000:
            raise ValueError('Pending attachments exceed 8 selections / 32 KB; /detach to clear')
        self.attachments.append(attachment)
        start, end = attachment['lines']
        self.notice = f'Attached {attachment["source"]} lines {start}–{end} · {attachment["bytes"]} bytes'
        self.append(f'[{self.notice}; next question only]\n')

    async def load_file(self, path, diff):
        try:
            item = await asyncio.to_thread(file_snapshot, self.args.workspace, path, diff)
            self.select_snapshot(item)
            self.notice = 'File snapshot ready; F8 or /attach selects evidence'
        except (OSError, ValueError) as exc:
            self.append(f'Cannot inspect: {exc}\n')
            self.notice = 'File inspection failed'
        finally:
            self.file_task = None

    def ui_command(self, prompt):
        command, _, arg = prompt.partition(' ')
        if command not in UI_COMMANDS:
            return False
        try:
            if command in {'/editor', '/terminal'}:
                self.shell.open()
                if arg.strip():
                    self.append('Run vi ' + shlex.quote(arg.strip()) + ' at the shell prompt.\n')
            elif command == '/pane': self.toggle_pane()
            elif command == '/pin': self.pin()
            elif command == '/detach':
                self.attachments = []
                self.notice = 'Attachments cleared'
            elif command == '/attach':
                start, end = map(int, arg.split(':'))
                self.attach(start, end)
            elif command == '/inspect':
                parts = shlex.split(arg)
                if len(parts) == 1 and parts[0] in {'docs', 'result', 'context', 'file'}:
                    self.switch_view(parts[0])
                elif len(parts) == 2 and parts[0] == 'docs': self.show_docs(parts[1])
                elif len(parts) == 2 and parts[0] in {'file', 'diff'}:
                    if self.file_task:
                        raise ValueError('A file snapshot is already loading')
                    self.file_task = self.app.create_background_task(self.load_file(parts[1], parts[0] == 'diff'))
                else: raise ValueError('Use /inspect docs TOOL, result, context, file PATH, or diff PATH')
        except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
            self.append(f'{command}: {exc}\n')
        return True

    def toggle_pane(self):
        if not self.shell.toggle():
            self.inspector_visible = not self.inspector_visible
        self.app.layout.focus(self.input_control)

    def shortcut(self, key):
        try:
            if key == 'f2':
                self.open_docs_picker()
            elif key in {'f3', 'f4'}:
                self.switch_view({'f3': 'result', 'f4': 'context'}[key])
            elif key == 'f5':
                self.shell.show_chat()
                self.help_visible = False
                self.hidden = True
            elif key == 'f6':
                if not self.shell.reveal():
                    if self.app.layout.has_focus(self.input_control):
                        self.app.layout.focus(self.inspector if self.inspector_visible else self.transcript)
                    else:
                        self.app.layout.focus(self.input_control)
            elif key == 'f7':
                self.pin()
            elif key == 'f8':
                if not self.app.layout.has_focus(self.inspector) and self.shell.alive():
                    self.shell.capture(self.shell.tmux('capture-pane', '-p', '-t', self.shell.pane).stdout, 'screen')
                    self.app.layout.focus(self.input_control)
                    return
                doc = self.inspector.buffer.document
                start, end = doc.selection_range() if doc.selection else (doc.cursor_position, doc.cursor_position)
                first = doc.translate_index_to_position(start)[0] - self.inspector_body_start + 1
                last = doc.translate_index_to_position(end)[0] - self.inspector_body_start + 1
                self.attach(first, last)
            elif key == 'f9':
                self.toggle_pane()
            elif key == 'f10':
                self.shell.open()
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            self.notice = str(exc)
        self.app.invalidate()

    def start_worker(self, prompt):
        self.stream_activity = 'starting'
        self.worker = TurnWorker(self.engine, self.args, self.runtime,
                                 self.messages, self.session, prompt)

    def receive(self, event):
        if event['kind'] == 'output':
            self.append(event['text'])
        elif event['kind'] == 'finished':
            self.messages, self.session = event['messages'], event['session']
            self.notice = f'Finished in {self.worker.elapsed:.1f}s'
            self.cleanup_worker()
        elif event['kind'] == 'worker_exit':
            self.append(f'\nWorker exited before completion (status {event["exit_code"]}).\n')
            self.cleanup_worker()
        elif event['kind'] == 'checkpoint':
            self.messages = event['messages']
        elif event['kind'] == 'request':
            self.last_request_id = self.record_snapshot(request_snapshot(event))
            self.stream_started = False
        elif event['kind'] == 'stream':
            self.stream_activity = f'{event["chunks"]} chunks · {event["thinking_chars"]} thinking chars'
            if event['delta']:
                if not self.stream_started:
                    self.append('\n◆ answer\n')
                    self.stream_started = True
                self.append(event['delta'])
        elif event['kind'] == 'model_usage':
            self.runtime.workspace_base_tokens = event.get('workspace_base_tokens')
            if self.stream_started:
                self.append('\n')
            item = self.store.items.get(self.last_request_id)
            if item:
                from dataclasses import replace
                meta = {**item.metadata, 'usage': {key: val for key, val in event.items() if key != 'kind'}}
                self.store.add(replace(item, metadata=meta))
                if self.inspector_id == item.id and not self.store.pinned:
                    self.render_inspector()
        elif event['kind'] == 'tool_start':
            self.pending_tools[event['call_id']] = event
            self.stream_activity = f'Tool: {event["name"]}'
        elif event['kind'] == 'tool_complete':
            self.pending_tools.pop(event['call_id'], None)
            self.record_snapshot(result_snapshot(event))

    def cleanup_worker(self, cancel=False):
        if self.worker:
            self.worker.close(cancel=cancel)
            self.worker = None

    def cancel(self):
        if self.worker:
            self.cleanup_worker(cancel=True)
            for call in self.pending_tools.values():
                self.record_snapshot(Snapshot('result', call['name'] + ' · interrupted',
                    'Cancelled before a result was received. Side effects may have occurred.',
                    {'call_id': call['call_id'], 'arguments': call['arguments'], 'complete': False}))
            self.pending_tools.clear()
            self.notice = 'Cancelled'
            self.append('\nStopped. Completed tool actions are not undone.\n')
        else:
            self.draft.reset()
            self.hidden = True

    def request_refresh(self):
        if not self.refresh_pending:
            self.refresh_pending = True
            self.notice = ('Waiting for the current turn to finish' if self.worker
                           else 'Refresh queued')
            self.append('\n' + self.notice + '\n')
            self.app.invalidate()

    def publish_activity(self, pid):
        # Only a per-pane worker PID crosses into the private Terminal roster.
        pane = os.getenv('TMUX_PANE')
        if not pane or not os.getenv('TMUX'):
            return
        try:
            if pid:
                self.shell.tmux('set-option', '-p', '-t', pane, '@bopbop_worker', str(pid), check=False)
            else:
                self.shell.tmux('set-option', '-pu', '-t', pane, '@bopbop_worker', check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass

    async def pump(self):
        try:
            await self.shell.start()
        except OSError as exc:
            if getattr(self, 'refresh_child', False):
                self.app.exit(exception=exc)
                return
            self.append(f'Shell capture unavailable: {exc}\n')
        if getattr(self, 'refresh_child', False):
            from bopbop_refresh import checkpoint
            self.notice = 'Refreshed'
            self.append('\nRefreshed · chat and shell preserved\n')
            (self.shell.root / 'ready').write_text('ready')
            checkpoint(self).unlink(missing_ok=True)
            self.refresh_live = True
            self.app.invalidate()
        published = None
        try:
            while True:
                active = self.worker or getattr(self, 'suggester', None)
                pid = active.process.pid if active else None
                if pid != published:
                    self.publish_activity(pid)
                    published = pid
                if self.worker:
                    for event in self.worker.poll():
                        self.receive(event)
                        if not self.worker:
                            break
                if self.refresh_pending and not self.worker and not self.file_task:
                    from bopbop_refresh import prepare
                    await prepare(self)
                await asyncio.sleep(.03)
        finally:
            if published:
                self.publish_activity(None)

    def bind_keys(self):
        editing = Condition(lambda: self.app.layout.has_focus(self.input_control))
        picking = Condition(lambda: self.app.layout.has_focus(self.docs_input))
        reading = Condition(lambda: self.app.layout.has_focus(self.inspector)
                            or self.app.layout.has_focus(self.transcript))
        @self.keys.add('up', filter=picking)
        @self.keys.add('down', filter=picking)
        def docs_arrow(event):
            count = len(self.docs_matches())
            if count:
                self.docs_selected = (self.docs_selected + (-1 if event.key_sequence[0].key == 'up' else 1)) % count
        @self.keys.add('enter', filter=picking)
        def docs_enter(event): self.choose_docs()
        @self.keys.add('a', filter=reading)
        def ask_selection(event):
            before = len(self.attachments)
            self.shortcut('f8')
            if len(self.attachments) > before:
                self.app.layout.focus(self.input_control)
                self.notice = 'Selection attached · type your question'
        def scroll_reader(event, handler):
            window = event.app.layout.current_window
            before = event.current_buffer.document.cursor_position_row
            offset = window.vertical_scroll
            handler(event)
            # Move the viewport with the cursor, even when the cursor's new
            # position would still fit on the old page (Vim Ctrl-D/U behavior).
            moved = event.current_buffer.document.cursor_position_row - before
            window.vertical_scroll = max(0, offset + moved)
        for key, handler in [('c-d', scroll_half_page_down), ('c-u', scroll_half_page_up),
                             ('c-f', scroll_forward), ('c-b', scroll_backward)]:
            self.keys.add(key, filter=reading)(lambda event, handler=handler: scroll_reader(event, handler))
        @self.keys.add('j', filter=reading)
        def down(event): event.current_buffer.cursor_down()
        @self.keys.add('y', filter=reading)
        def copy(event):
            reader = self.inspector if self.app.layout.has_focus(self.inspector) else self.transcript
            self.copy_reader(reader)
        @self.keys.add('k', filter=reading)
        def up(event): event.current_buffer.cursor_up()
        @self.keys.add('h', filter=reading)
        def left(event): event.current_buffer.cursor_left()
        @self.keys.add('l', filter=reading)
        def right(event): event.current_buffer.cursor_right()
        @self.keys.add('g', 'g', filter=reading)
        def top(event): event.current_buffer.cursor_position = 0
        @self.keys.add('G', filter=reading)
        def bottom(event): event.current_buffer.cursor_position = len(event.current_buffer.text)
        @self.keys.add('0', filter=reading)
        def line_start(event):
            event.current_buffer.cursor_position += event.current_buffer.document.get_start_of_line_position()
        @self.keys.add('$', filter=reading)
        def line_end(event):
            event.current_buffer.cursor_position += event.current_buffer.document.get_end_of_line_position()
        @self.keys.add('enter', filter=editing)
        def enter(event): self.choose(submit=True)
        @self.keys.add('tab', filter=editing)
        def tab(event): self.choose()
        @self.keys.add('up', filter=editing)
        @self.keys.add('down', filter=editing)
        def arrow(event):
            delta = -1 if event.key_sequence[0].key == 'up' else 1
            found = self.matches() if not self.hidden and not self.recalled and not self.active_tool() else []
            if found:
                self.selected = (self.selected + delta) % len(found)
            else:
                self.history_move(delta)
        @self.keys.add('escape')
        def escape(event):
            self.help_visible = False
            if self.docs_picking:
                self.docs_picking = False
                self.app.layout.focus(self.inspector)
                return
            self.hidden = True
            self.app.layout.focus(self.input_control)
        @self.keys.add('f1')
        def help_(event):
            if self.help_visible:
                self.help_visible = False
                return
            if self.active_tool() and self.app.layout.has_focus(self.input_control):
                if self.expanded and not self.hidden:
                    self.hidden = True
                    self.expanded = False
                else:
                    self.expanded = True
                    self.hidden = False
            else:
                self.help_visible = not self.help_visible
            self.help_offset = 0
        @self.keys.add('pageup', filter=editing)
        @self.keys.add('pagedown', filter=editing)
        def page(event):
            delta = -6 if event.key_sequence[0].key == 'pageup' else 6
            if self.active_tool() and not self.hidden:
                self.help_offset = max(0, self.help_offset + delta)
            else:
                self.app.layout.focus(self.transcript)
                self.transcript.buffer.cursor_up(count=8) if delta < 0 else self.transcript.buffer.cursor_down(count=8)
        for n in (2, 3, 4, 5, 6, 7, 8, 9, 10):
            key = f'f{n}'
            self.keys.add(key)(lambda event, key=key: self.shortcut(key))
        @self.keys.add('escape', 'left')
        def older(event): self.cycle_snapshot(-1)
        @self.keys.add('escape', 'right')
        def newer(event): self.cycle_snapshot(1)
        @self.keys.add('escape', '-')
        def smaller(event): self.inspector_ratio = max(.3, self.inspector_ratio - .05)
        @self.keys.add('escape', '+')
        def larger(event): self.inspector_ratio = min(.7, self.inspector_ratio + .05)
        @self.keys.add('c-c')
        def cancel(event): self.cancel()
        @self.keys.add('c-d', filter=editing)
        def quit_(event):
            if not self.draft.text:
                self.cancel()
                self.app.exit()
            else:
                self.draft.delete()

    def run(self):
        ensure_tmux()
        from bopbop_refresh import run
        run(self)


class ToolConsoleUI(TerminalUI):
    """Explicit-selection console sharing terminal readers and tool dispatch."""

    def __init__(self, *args, **kwargs):
        import time
        self.candidates = []
        self.pending_draft = None
        self.pending_text = ''
        self.lookup_target = None
        self.executing_lookup = None
        self.record_choices = False
        self.after_call_notice = None
        self.shown_call = None
        self.suggester = None
        self.revision = 0
        self.suggested_revision = -1
        self.changed_at = time.monotonic()
        super().__init__(*args, **kwargs)
        self.transcript.buffer.set_document(Document(
            'Describe a task or begin typing. Suggestions never execute by themselves.\n'
            'F2 browses enabled tools. Results below come directly from tools.\n'), bypass_readonly=True)
        # Inline suggestions wrap and never obscure the prompt or result reader.
        self.root = HSplit([
            Window(FormattedTextControl(self.header), height=1),
            Window(FormattedTextControl(lambda: '\n'.join(self.key_guide_lines())),
                   height=lambda: len(self.key_guide_lines())),
            self.body, self.search, Window(height=1, char='─', style='class:rule'),
            self.input_window,
            Window(FormattedTextControl(self.console_cards), wrap_lines=True,
                   height=lambda: Dimension(min=0, preferred=self.card_height(), max=self.card_height())),
            Window(FormattedTextControl(self.footer), height=1),
        ])
        self.app.layout = Layout(self.root, focused_element=self.input_control)
        self.input_window.get_line_prefix = lambda line, wrap: [('class:brand',
            (self.pending_draft['missing'][0] + '> ' if self.pending_draft else 'bopbop> ')
            if line == wrap == 0 else '        ')]

    def before_render(self, app):
        self.shown_call = (self.call_text(self.candidates[self.selected])
                           if self.candidates and not self.hidden else None)
        if (self.inspector_visible and app.output.get_size().columns < 100
                and app.layout.has_focus(self.transcript)):
            app.layout.focus(self.inspector)

    def header(self):
        return [('class:brand', ' ● bopbop · tool console  '),
                ('class:muted', f'{self.args.model} · explicit execution')]

    def key_guide_lines(self):
        labels = ['↑↓ choose', 'Tab edit call', 'Enter select/run', 'Esc dismiss',
                  'F2 Tools', 'F3 Result', 'F6 Focus', 'F10 Shell', 'Ctrl-C stop', 'Ctrl-D quit']
        width = self.app.output.get_size().columns if hasattr(self, 'app') else 80
        rows, row = [], ''
        for label in labels:
            if row and len(row) + len(label) + 3 > width:
                rows.append(row); row = ''
            row += (' · ' if row else '') + label
        return rows + [row]

    def footer(self):
        if self.worker:
            return [('class:status', f' Running {self.worker.elapsed:.1f}s · Ctrl-C stop')]
        return [('class:status', ' ' + safe_text(self.notice))]

    @staticmethod
    def call_text(candidate):
        return '/call ' + candidate['name'] + ' ' + json.dumps(candidate['arguments'], ensure_ascii=False)

    def matches(self):
        return [(self.call_text(c), '') for c in self.candidates] if not self.hidden else []

    def changed(self, unused):
        import time
        self.revision += 1
        self.changed_at = time.monotonic()
        self.candidates = []
        self.lookup_target = None
        self.record_choices = False
        self.shown_call = None
        self.selected = 0
        super().changed(unused)

    def console_cards(self):
        rows = []
        if self.hidden:
            return rows
        start = min(self.selected, max(0, len(self.candidates) - 2))
        for i, candidate in enumerate(self.candidates[start:start + 2], start):
            definition, _ = find_tool(self.runtime, candidate['name'])
            style = 'class:selected' if i == self.selected else 'class:tool'
            title = definition.get('display_name', definition['name'].replace('_', ' '))
            for argument, labels in definition.get('display_variants', {}).items():
                title = labels.get(candidate['arguments'].get(argument), title)
            if self.record_choices:
                title = 'Use ' + candidate.get('choice_label', title)
            rows.append((style, ('› ' if i == self.selected else '  ') + safe_text(title) + '\n'))
            rows.append(('class:tool', '  ' + safe_text(self.call_text(candidate)) + '\n'))
            if candidate.get('missing'):
                rows.append(('class:tool', '  Needs: ' + ', '.join(candidate['missing']) +
                             (' · Enter offers lookup' if candidate['state'] == 'needs_lookup' else ' · Enter fills the next field') + '\n'))
            elif candidate.get('provenance'):
                labels = {'user_text': 'your text', 'user_field': 'your entry', 'tool_result': 'tool result', 'declared_default': 'default', 'resolver_declaration': 'lookup setup', 'proposed': 'suggested'}
                origins = ', '.join(f"{field}: {labels.get(source['kind'], source['kind'])}" for field, source in candidate['provenance'].items())
                rows.append(('class:muted', '  Values · ' + safe_text(origins) + '\n'))
            # Tool-owned prose, never a generated safety label or explanation.
            rows.append(('class:muted', '  ' + safe_text(definition.get('effects',
                'Effects not declared · F2 shows tool documentation')) + '\n'))
        return rows

    def card_height(self):
        width = max(1, self.app.output.get_size().columns)
        rows = sum(max(1, (get_cwidth(line) + width - 1) // width)
                   for _, text in self.console_cards() for line in text.rstrip('\n').split('\n'))
        return min(rows, max(0, self.app.output.get_size().rows // 2))

    def present_draft(self, draft):
        call = self.call_text(draft)
        self.pending_draft = None
        self.lookup_target = None
        self.record_choices = False
        self.selected = 0
        self.draft.document = Document(call, len(call))
        self.candidates = [draft]
        self.hidden = False
        self.notice = ('Ready · inspect the call, then Enter to execute' if draft['state'] == 'ready'
                       else 'Needs ' + ', '.join(draft['missing']) + ' · Enter to continue')

    def choose(self, submit=False):
        from bopbop_suggestions import resolver_call
        if self.worker:
            self.notice = 'Still running; draft kept. Ctrl-C stops execution.'
            return
        if self.pending_draft:
            if submit:
                self.submit()
            return
        if self.candidates and not self.hidden:
            candidate = self.candidates[self.selected]
            call = self.call_text(candidate)
            if submit and self.shown_call != call:
                self.notice = 'Selection updated; inspect the call and press Enter.'
                return
            if submit and self.record_choices:
                self.present_draft(candidate)
                self.notice = 'Filled from selected tool evidence · Enter executes the displayed call'
                return
            if submit and candidate.get('missing'):
                try:
                    lookup = resolver_call(candidate, self.runtime.tool_definitions)
                except ValueError as exc:
                    self.notice = str(exc)
                    lookup = None
                if lookup:
                    self.lookup_target = candidate
                    self.candidates = [lookup]
                    self.selected = 0
                    self.shown_call = None
                    self.notice = 'Lookup available · Enter runs this lookup only; no target call yet'
                else:
                    self.pending_text = self.draft.text
                    self.pending_draft = candidate
                    self.draft.reset()
                    self.changed(None)
                    field = candidate['missing'][0]
                    definition, _ = find_tool(self.runtime, candidate['name'])
                    prop = definition['parameters']['properties'][field]
                    self.notice = field + ': ' + prop.get('description', 'Enter a ' + prop['type']) + ' · Esc returns to request'
                return
            target = self.lookup_target
            self.draft.document = Document(call, len(call))
            if submit:
                self.submit()
                if target and self.worker:
                    self.executing_lookup = (target, self.revision)
        elif submit:
            self.submit()

    def submit(self):
        from bopbop_tool_ui import parse_call
        text = self.draft.text.strip()
        if not text or self.worker:
            return
        if self.pending_draft:
            from bopbop_packs import validate_arguments
            from bopbop_suggestions import build_draft
            candidate = self.pending_draft
            field = candidate['missing'][0]
            definition, pack = find_tool(self.runtime, candidate['name'])
            prop = definition['parameters']['properties'][field]
            try:
                value = text if prop['type'] == 'string' else json.loads(text)
                validate_arguments({'properties': {field: prop}}, {field: value}, pack_protocol=pack is not None)
                updated = build_draft({'name': candidate['name'], 'arguments': {**candidate['arguments'], field: value}},
                    self.runtime.tool_definitions, provenance={**candidate['provenance'], field: {'kind': 'user_field'}})
            except (ValueError, TypeError) as exc:
                self.notice = safe_text(str(exc))
                return
            self.present_draft(updated)
            return
        if text in {'/exit', '/tools', '/terminal', '/editor'} or text.startswith('/tools '):
            return super().submit()
        if text.startswith('/call '):
            try:
                name, arguments, question = parse_call(text[6:], self.runtime)
                if question is not None:
                    raise ValueError('The console displays tool results directly; remove the :: question.')
            except (ValueError, TypeError) as exc:
                self.notice = safe_text(str(exc))
                return
            call = self.call_text({'name': name, 'arguments': arguments})
            self.history.append(call)
            self.history_index = len(self.history)
            self.draft.reset()
            self.changed(None)  # Buffer.reset does not emit a text-change event.
            self.append('\n› ' + call + '\n')
            self.start_worker(call)
        elif text.startswith('/'):
            self.notice = 'Use /tools to browse or /call TOOL {JSON} to execute.'
        else:
            self.hidden = False
            self.suggested_revision = -1
            self.changed_at = 0
            self.notice = 'Requesting suggestions; nothing has executed.'

    def shortcut(self, key):
        if key == 'f8':
            self.notice = 'This console uses the prompt and tool declarations; attachments are not sent.'
        else:
            super().shortcut(key)

    def start_worker(self, prompt):
        self.stream_activity = "starting"
        self.worker = TurnWorker(self.engine, self.args, self.runtime, self.messages,
                                 self.session, prompt, operation="call")

    def request_refresh(self):
        self.notice = "Close and reopen the console to load changed code."

    def receive(self, event):
        if event['kind'] == 'tool_complete' and self.executing_lookup:
            from bopbop_suggestions import resolved_choices
            draft, revision = self.executing_lookup
            self.executing_lookup = None
            if revision == self.revision:
                try:
                    self.candidates = resolved_choices(draft, self.runtime.tool_definitions, event)
                    self.record_choices = bool(self.candidates)
                    self.selected = 0
                    self.hidden = False
                    self.after_call_notice = (f'{len(self.candidates)} returned choices · arrows browse · Enter fills draft, not execution'
                                             if self.candidates else 'Lookup returned no usable choices. Nothing was filled.')
                except (ValueError, TypeError) as exc:
                    self.after_call_notice = str(exc)
        super().receive(event)
        if event['kind'] == 'finished' and self.after_call_notice:
            self.notice = self.after_call_notice
            self.after_call_notice = None

    def bind_keys(self):
        super().bind_keys()
        @self.keys.add('escape')
        def console_escape(event):
            if self.pending_draft:
                text = self.pending_text
                self.pending_draft = None
                self.draft.document = Document(text, len(text))
            self.lookup_target = None
            self.executing_lookup = None
            self.record_choices = False
            self.help_visible = False
            if self.docs_picking:
                self.docs_picking = False
                self.app.layout.focus(self.inspector)
            else:
                self.hidden = True
                self.app.layout.focus(self.input_control)
            self.notice = 'Dismissed · running call continues' if self.worker else 'Draft dismissed'

    def cancel(self):
        self.pending_draft = None
        self.lookup_target = None
        self.executing_lookup = None
        self.record_choices = False
        self.after_call_notice = None
        super().cancel()
        self.candidates = []
        self.shown_call = None
        self.revision += 1

    def close_suggester(self):
        if self.suggester:
            self.suggester.close(cancel=True)
            self.suggester = None

    async def suggestion_loop(self):
        import time
        try:
            while True:
                if self.suggester:
                    if self.suggested_revision != self.revision or self.hidden or self.worker:
                        self.close_suggester()
                    else:
                        for event in self.suggester.poll():
                            if event['kind'] == 'suggestions':
                                self.candidates = event['candidates']
                                self.notice = (f'{len(self.candidates)} suggestions · Enter runs the selected call'
                                               if self.candidates else 'No capability match found · refine request or F2 browse')
                                if self.candidates and self.candidates[0].get('missing'):
                                    self.notice = 'Matched a capability · needs ' + ', '.join(self.candidates[0]['missing']) + ' · Enter to continue'
                            elif event['kind'] == 'output':
                                error = safe_text(event['text']).strip()
                                if error:
                                    self.notice = error
                            elif event['kind'] in {'finished', 'worker_exit'}:
                                self.close_suggester()
                                break
                        self.app.invalidate()
                text = self.draft.text.strip()
                if (not self.suggester and not self.worker and not self.pending_draft and not self.lookup_target and not self.record_choices and not self.hidden and text
                        and not text.startswith('/') and self.suggested_revision != self.revision
                        and time.monotonic() - self.changed_at >= .45):
                    self.suggested_revision = self.revision
                    self.notice = 'Finding tool calls… nothing is executing'
                    self.suggester = TurnWorker(self.engine, self.args, self.runtime, [], self.session,
                                                text, operation='suggest')
                await asyncio.sleep(.05)
        finally:
            self.close_suggester()

    async def pump(self):
        task = asyncio.create_task(self.suggestion_loop())
        try:
            await super().pump()
        finally:
            task.cancel()
            self.close_suggester()

    def run(self):
        try:
            super().run()
        finally:
            self.close_suggester()
