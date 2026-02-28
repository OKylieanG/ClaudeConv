#!/usr/bin/env python3
"""
Conversation Parser & Exporter
-------------------------------
Parses a Claude conversations.json export file, displays all conversations
in a scrollable checklist, and exports selected conversations as clean
text/HTML documents (with optional inclusion of "thinking" content from Claude).

Usage:
    python conversation_parser.py
    python conversation_parser.py /path/to/conversations.json
"""

import json
import os
import sys
import html
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from datetime import datetime
from pathlib import Path


class ConversationParser:
    """Handles loading and parsing the conversations.json file."""

    def __init__(self, filepath):
        self.filepath = filepath
        self.conversations = []
        self.load()

    def load(self):
        with open(self.filepath, "r", encoding="utf-8") as f:
            data = json.load(f)

        # The export can be a list of conversations or a dict with a key
        if isinstance(data, list):
            raw = data
        elif isinstance(data, dict):
            # Try common wrapper keys
            for key in ("conversations", "chats", "data"):
                if key in data and isinstance(data[key], list):
                    raw = data[key]
                    break
            else:
                # Maybe the dict IS a single conversation
                raw = [data]
        else:
            raw = []

        for conv in raw:
            parsed = self._parse_conversation(conv)
            if parsed:
                self.conversations.append(parsed)

        # Sort by created date descending (newest first)
        self.conversations.sort(key=lambda c: c["created_at_raw"], reverse=True)

    def _parse_conversation(self, conv):
        """Extract metadata and messages from a single conversation object."""
        try:
            uuid = conv.get("uuid", conv.get("id", "unknown"))
            name = conv.get("name", "").strip()
            created = conv.get("created_at", conv.get("create_time", ""))
            updated = conv.get("updated_at", conv.get("update_time", ""))

            # Parse messages - Claude export uses "chat_messages"
            raw_messages = conv.get("chat_messages", conv.get("messages", []))
            messages = []

            for msg in raw_messages:
                parsed_msg = self._parse_message(msg)
                if parsed_msg:
                    messages.append(parsed_msg)

            if not messages:
                return None

            # Auto-generate name from first human message if blank
            if not name:
                for m in messages:
                    if m["role"] == "human":
                        name = m["text"][:80].replace("\n", " ").strip()
                        if len(m["text"]) > 80:
                            name += "..."
                        break
                if not name:
                    name = f"Conversation {uuid[:8]}"

            # Format dates for display
            created_display = self._format_date(created)

            return {
                "uuid": uuid,
                "name": name,
                "created_at": created_display,
                "created_at_raw": created or "",
                "updated_at": self._format_date(updated),
                "message_count": len(messages),
                "messages": messages,
            }
        except Exception as e:
            print(f"Warning: Failed to parse conversation: {e}")
            return None

    def _parse_message(self, msg):
        """Parse a single message, extracting text and filtering out thinking."""
        sender = msg.get("sender", msg.get("role", "unknown")).lower()

        # Normalize sender names
        if sender in ("human", "user"):
            role = "human"
        elif sender in ("assistant", "bot", "claude"):
            role = "assistant"
        else:
            role = sender

        # Extract text content, separately collecting "thinking" blocks
        text_parts = []
        thinking_parts = []

        # Method 1: "content" array (Claude's format)
        content = msg.get("content", [])
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict):
                    block_type = block.get("type", "text")
                    if block_type in ("thinking", "tool_thinking"):
                        thinking_val = block.get("thinking", block.get("text", ""))
                        if thinking_val and thinking_val.strip():
                            thinking_parts.append(thinking_val)
                        continue
                    if block_type == "text":
                        text_val = block.get("text", "")
                        if text_val.strip():
                            text_parts.append(text_val)
                    elif block_type == "tool_result":
                        # Include tool results as context
                        tool_text = block.get("text", block.get("output", ""))
                        if tool_text and isinstance(tool_text, str) and tool_text.strip():
                            text_parts.append(f"[Tool Result]: {tool_text}")
                        # Check nested content in tool results
                        nested = block.get("content", [])
                        if isinstance(nested, list):
                            for nb in nested:
                                if isinstance(nb, dict) and nb.get("type") == "text":
                                    t = nb.get("text", "")
                                    if t.strip():
                                        text_parts.append(t)
                elif isinstance(block, str):
                    if block.strip():
                        text_parts.append(block)
        elif isinstance(content, str):
            if content.strip():
                text_parts.append(content)

        # Method 2: Direct "text" field
        if not text_parts:
            direct_text = msg.get("text", "")
            if isinstance(direct_text, str) and direct_text.strip():
                text_parts.append(direct_text)

        # Method 3: "parts" field (some export formats)
        if not text_parts:
            parts = msg.get("parts", [])
            for part in parts:
                if isinstance(part, str) and part.strip():
                    text_parts.append(part)

        if not text_parts:
            return None

        combined_text = "\n\n".join(text_parts)

        # Get timestamp
        timestamp = msg.get("created_at", msg.get("create_time", ""))

        return {
            "role": role,
            "text": combined_text,
            "thinking": "\n\n".join(thinking_parts),
            "timestamp": self._format_date(timestamp),
        }

    def _format_date(self, date_str):
        if not date_str:
            return ""
        try:
            # Handle ISO format with timezone
            clean = date_str.replace("Z", "+00:00")
            dt = datetime.fromisoformat(clean)
            return dt.strftime("%Y-%m-%d %H:%M")
        except Exception:
            return str(date_str)[:16]


class ExportEngine:
    """Exports selected conversations to formatted documents."""

    @staticmethod
    def export_to_html(conversation, output_dir, include_thinking=False):
        """Export a single conversation to a styled HTML file."""
        safe_name = "".join(
            c if c.isalnum() or c in " -_" else "_" for c in conversation["name"]
        )[:60].strip()
        filename = f"{safe_name}.html"
        filepath = os.path.join(output_dir, filename)

        # Handle duplicate filenames
        counter = 1
        while os.path.exists(filepath):
            filename = f"{safe_name}_{counter}.html"
            filepath = os.path.join(output_dir, filename)
            counter += 1

        html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{html.escape(conversation['name'])}</title>
<style>
    * {{ margin: 0; padding: 0; box-sizing: border-box; }}
    body {{
        font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
        background: #f8f9fa;
        color: #1a1a2e;
        line-height: 1.65;
        padding: 0;
    }}
    .header {{
        background: linear-gradient(135deg, #2d1b69 0%, #11998e 100%);
        color: white;
        padding: 2.5rem 2rem;
        margin-bottom: 0;
    }}
    .header h1 {{
        font-size: 1.6rem;
        font-weight: 600;
        margin-bottom: 0.5rem;
        line-height: 1.3;
    }}
    .header .meta {{
        font-size: 0.85rem;
        opacity: 0.85;
    }}
    .conversation {{
        max-width: 860px;
        margin: 2rem auto;
        padding: 0 1.5rem 3rem;
    }}
    .message {{
        margin-bottom: 1.5rem;
        padding: 1.25rem 1.5rem;
        border-radius: 12px;
        position: relative;
    }}
    .message.human {{
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-left: 4px solid #6366f1;
    }}
    .message.assistant {{
        background: #f0fdf4;
        border: 1px solid #d1fae5;
        border-left: 4px solid #10b981;
    }}
    .message .role {{
        font-size: 0.75rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        margin-bottom: 0.5rem;
    }}
    .message.human .role {{ color: #6366f1; }}
    .message.assistant .role {{ color: #059669; }}
    .message .timestamp {{
        font-size: 0.7rem;
        color: #94a3b8;
        float: right;
        margin-top: -0.2rem;
    }}
    .message .body {{
        white-space: pre-wrap;
        word-wrap: break-word;
        font-size: 0.95rem;
    }}
    .message .body code {{
        background: #f1f5f9;
        padding: 0.15em 0.4em;
        border-radius: 4px;
        font-size: 0.88em;
        font-family: 'Fira Code', 'Cascadia Code', 'Consolas', monospace;
    }}
    .message .body pre {{
        background: #1e293b;
        color: #e2e8f0;
        padding: 1rem;
        border-radius: 8px;
        overflow-x: auto;
        margin: 0.75rem 0;
        font-size: 0.85rem;
        line-height: 1.5;
    }}
    .message .body pre code {{
        background: none;
        padding: 0;
        color: inherit;
    }}
    @media print {{
        .header {{ break-after: avoid; }}
        .message {{ break-inside: avoid; }}
    }}
    .thinking-block {{
        margin-top: 0.75rem;
        border: 1px solid #e0d7f5;
        border-radius: 8px;
        overflow: hidden;
    }}
    .thinking-block summary {{
        background: #f3eeff;
        color: #7c3aed;
        font-size: 0.75rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        padding: 0.4rem 0.75rem;
        cursor: pointer;
        user-select: none;
    }}
    .thinking-block summary:hover {{ background: #ede9fe; }}
    .thinking-block .thinking-body {{
        background: #faf8ff;
        padding: 0.75rem 1rem;
        white-space: pre-wrap;
        word-wrap: break-word;
        font-size: 0.88rem;
        color: #4c1d95;
        line-height: 1.6;
    }}
    /* MathJax overrides */
    .MathJax {{ font-size: 1.05em !important; }}
    mjx-container[display="true"] {{
        margin: 0.75em 0 !important;
        overflow-x: auto;
    }}
</style>
<script>
MathJax = {{
    tex: {{
        inlineMath: [['$', '$'], ['\\\\(', '\\\\)']],
        displayMath: [['$$', '$$'], ['\\\\[', '\\\\]']],
        processEscapes: true
    }},
    options: {{
        skipHtmlTags: ['script', 'noscript', 'style', 'textarea', 'pre', 'code']
    }}
}};
</script>
<script src="https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-mml-chtml.js" async></script>
</head>
<body>
<div class="header">
    <h1>{html.escape(conversation['name'])}</h1>
    <div class="meta">
        Created: {conversation['created_at']} &nbsp;|&nbsp;
        Messages: {conversation['message_count']} &nbsp;|&nbsp;
        ID: {conversation['uuid'][:12]}...
    </div>
</div>
<div class="conversation">
"""
        for msg in conversation["messages"]:
            role_class = msg["role"]
            role_label = "You" if msg["role"] == "human" else "Claude"
            timestamp = msg.get("timestamp", "")
            body = html.escape(msg["text"])

            # Basic markdown-ish rendering for code blocks
            import re

            # Fenced code blocks
            def replace_code_block(m):
                lang = m.group(1) or ""
                code = m.group(2)
                return f'<pre><code class="{html.escape(lang)}">{code}</code></pre>'

            body = re.sub(
                r"```(\w*)\n(.*?)```", replace_code_block, body, flags=re.DOTALL
            )
            # Inline code
            body = re.sub(r"`([^`]+)`", r"<code>\1</code>", body)

            ts_html = f'<span class="timestamp">{timestamp}</span>' if timestamp else ""

            thinking_html = ""
            if include_thinking and msg.get("thinking"):
                thinking_text = html.escape(msg["thinking"])
                thinking_html = f'    <details class="thinking-block">\n        <summary>Thinking</summary>\n        <div class="thinking-body">{thinking_text}</div>\n    </details>\n'

            html_content += f"""    <div class="message {role_class}">
        {ts_html}
        <div class="role">{role_label}</div>
        <div class="body">{body}</div>
{thinking_html}    </div>
"""

        html_content += """</div>
</body>
</html>"""

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(html_content)

        return filepath

    @staticmethod
    def export_to_text(conversation, output_dir, include_thinking=False):
        """Export a single conversation to a plain text file."""
        safe_name = "".join(
            c if c.isalnum() or c in " -_" else "_" for c in conversation["name"]
        )[:60].strip()
        filename = f"{safe_name}.txt"
        filepath = os.path.join(output_dir, filename)

        counter = 1
        while os.path.exists(filepath):
            filename = f"{safe_name}_{counter}.txt"
            filepath = os.path.join(output_dir, filename)
            counter += 1

        lines = []
        lines.append("=" * 70)
        lines.append(f"  {conversation['name']}")
        lines.append(f"  Created: {conversation['created_at']}")
        lines.append(f"  Messages: {conversation['message_count']}")
        lines.append("=" * 70)
        lines.append("")

        for msg in conversation["messages"]:
            role_label = "YOU" if msg["role"] == "human" else "CLAUDE"
            ts = f"  [{msg['timestamp']}]" if msg.get("timestamp") else ""
            lines.append(f"--- {role_label}{ts} ---")
            lines.append("")
            lines.append(msg["text"])
            if include_thinking and msg.get("thinking"):
                lines.append("")
                lines.append("  [THINKING]")
                lines.append("")
                for line in msg["thinking"].splitlines():
                    lines.append(f"  {line}")
            lines.append("")
            lines.append("")

        with open(filepath, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

        return filepath


class App(tk.Tk):
    """Main GUI application."""

    def __init__(self):
        super().__init__()

        self.title("Conversation Parser & Exporter")
        self.geometry("950x700")
        self.minsize(700, 500)
        self.configure(bg="#f0f2f5")

        self.parser = None
        self.check_vars = []  # List of (BooleanVar, conversation_index)

        self._build_ui()

        # Auto-load if a path was passed as argument
        if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
            self.load_file(sys.argv[1])

    def _build_ui(self):
        # --- Top toolbar ---
        toolbar = tk.Frame(self, bg="#ffffff", bd=0, relief="flat", padx=12, pady=10)
        toolbar.pack(fill="x", side="top")

        btn_load = tk.Button(
            toolbar,
            text="📂 Load conversations.json",
            command=self.on_load,
            font=("Segoe UI", 10),
            bg="#6366f1",
            fg="white",
            activebackground="#4f46e5",
            activeforeground="white",
            relief="flat",
            padx=14,
            pady=6,
            cursor="hand2",
        )
        btn_load.pack(side="left")

        self.lbl_status = tk.Label(
            toolbar,
            text="No file loaded",
            font=("Segoe UI", 9),
            bg="#ffffff",
            fg="#64748b",
        )
        self.lbl_status.pack(side="left", padx=15)

        # Search
        tk.Label(toolbar, text="🔍", bg="#ffffff", font=("Segoe UI", 11)).pack(
            side="left", padx=(20, 2)
        )
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", self._on_search)
        search_entry = tk.Entry(
            toolbar,
            textvariable=self.search_var,
            font=("Segoe UI", 10),
            relief="solid",
            bd=1,
            width=25,
        )
        search_entry.pack(side="left", padx=4)

        # --- Selection toolbar ---
        sel_bar = tk.Frame(self, bg="#f0f2f5", padx=12, pady=4)
        sel_bar.pack(fill="x", side="top")

        btn_all = tk.Button(
            sel_bar,
            text="Select All",
            command=self.select_all,
            font=("Segoe UI", 9),
            relief="flat",
            bg="#e2e8f0",
            padx=8,
            pady=3,
            cursor="hand2",
        )
        btn_all.pack(side="left", padx=(0, 4))

        btn_none = tk.Button(
            sel_bar,
            text="Select None",
            command=self.select_none,
            font=("Segoe UI", 9),
            relief="flat",
            bg="#e2e8f0",
            padx=8,
            pady=3,
            cursor="hand2",
        )
        btn_none.pack(side="left", padx=4)

        btn_invert = tk.Button(
            sel_bar,
            text="Invert",
            command=self.invert_selection,
            font=("Segoe UI", 9),
            relief="flat",
            bg="#e2e8f0",
            padx=8,
            pady=3,
            cursor="hand2",
        )
        btn_invert.pack(side="left", padx=4)

        self.lbl_selected = tk.Label(
            sel_bar,
            text="0 selected",
            font=("Segoe UI", 9),
            bg="#f0f2f5",
            fg="#64748b",
        )
        self.lbl_selected.pack(side="left", padx=15)

        # --- Main scrollable list ---
        list_frame = tk.Frame(self, bg="#f0f2f5", padx=12, pady=4)
        list_frame.pack(fill="both", expand=True)

        canvas = tk.Canvas(list_frame, bg="#ffffff", highlightthickness=1, highlightbackground="#e2e8f0")
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=canvas.yview)
        self.scroll_frame = tk.Frame(canvas, bg="#ffffff")

        self.scroll_frame.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=self.scroll_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Mouse wheel scrolling
        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind_all("<MouseWheel>", _on_mousewheel)
        # Linux scroll
        canvas.bind_all("<Button-4>", lambda e: canvas.yview_scroll(-3, "units"))
        canvas.bind_all("<Button-5>", lambda e: canvas.yview_scroll(3, "units"))

        self.canvas = canvas

        # --- Bottom action bar ---
        action_bar = tk.Frame(self, bg="#ffffff", bd=0, padx=12, pady=12)
        action_bar.pack(fill="x", side="bottom")

        # Export format
        tk.Label(
            action_bar, text="Format:", font=("Segoe UI", 9), bg="#ffffff"
        ).pack(side="left")
        self.format_var = tk.StringVar(value="html")
        fmt_html = tk.Radiobutton(
            action_bar,
            text="HTML",
            variable=self.format_var,
            value="html",
            font=("Segoe UI", 9),
            bg="#ffffff",
        )
        fmt_html.pack(side="left", padx=(4, 0))
        fmt_txt = tk.Radiobutton(
            action_bar,
            text="Plain Text",
            variable=self.format_var,
            value="text",
            font=("Segoe UI", 9),
            bg="#ffffff",
        )
        fmt_txt.pack(side="left", padx=4)

        self.include_thinking_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            action_bar,
            text="Include thinking",
            variable=self.include_thinking_var,
            font=("Segoe UI", 9),
            bg="#ffffff",
            activebackground="#ffffff",
        ).pack(side="left", padx=(12, 0))

        # GO button
        self.btn_go = tk.Button(
            action_bar,
            text="🚀  GO — Export Selected",
            command=self.on_go,
            font=("Segoe UI", 11, "bold"),
            bg="#10b981",
            fg="white",
            activebackground="#059669",
            activeforeground="white",
            relief="flat",
            padx=24,
            pady=8,
            cursor="hand2",
            state="disabled",
        )
        self.btn_go.pack(side="right")

    def on_load(self):
        filepath = filedialog.askopenfilename(
            title="Select conversations.json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if filepath:
            self.load_file(filepath)

    def load_file(self, filepath):
        try:
            self.lbl_status.config(text="Loading...", fg="#f59e0b")
            self.update_idletasks()

            self.parser = ConversationParser(filepath)
            count = len(self.parser.conversations)
            self.lbl_status.config(
                text=f"Loaded {count} conversations from {os.path.basename(filepath)}",
                fg="#10b981",
            )
            self._populate_list()
            self.btn_go.config(state="normal")

        except Exception as e:
            messagebox.showerror("Load Error", f"Failed to parse file:\n\n{e}")
            self.lbl_status.config(text="Load failed", fg="#ef4444")

    def _populate_list(self, filter_text=""):
        # Clear existing items
        for widget in self.scroll_frame.winfo_children():
            widget.destroy()
        self.check_vars.clear()

        if not self.parser:
            return

        filter_lower = filter_text.lower()

        for idx, conv in enumerate(self.parser.conversations):
            # Apply search filter
            if filter_lower:
                searchable = f"{conv['name']} {conv['created_at']}".lower()
                if filter_lower not in searchable:
                    continue

            var = tk.BooleanVar(value=False)
            self.check_vars.append((var, idx))

            row = tk.Frame(self.scroll_frame, bg="#ffffff", padx=8, pady=2)
            row.pack(fill="x", anchor="w")

            cb = tk.Checkbutton(
                row,
                variable=var,
                bg="#ffffff",
                activebackground="#ffffff",
                command=self._update_selected_count,
            )
            cb.pack(side="left", padx=(0, 6))

            # Conversation info
            info = tk.Frame(row, bg="#ffffff")
            info.pack(side="left", fill="x", expand=True)

            name_lbl = tk.Label(
                info,
                text=conv["name"],
                font=("Segoe UI", 10),
                bg="#ffffff",
                fg="#1e293b",
                anchor="w",
                wraplength=600,
                justify="left",
            )
            name_lbl.pack(anchor="w")

            meta_text = f"{conv['created_at']}   •   {conv['message_count']} messages"
            meta_lbl = tk.Label(
                info,
                text=meta_text,
                font=("Segoe UI", 8),
                bg="#ffffff",
                fg="#94a3b8",
                anchor="w",
            )
            meta_lbl.pack(anchor="w")

            # Separator line
            sep = tk.Frame(self.scroll_frame, bg="#f1f5f9", height=1)
            sep.pack(fill="x", padx=8)

        self._update_selected_count()

    def _on_search(self, *args):
        self._populate_list(self.search_var.get())

    def _update_selected_count(self):
        count = sum(1 for var, _ in self.check_vars if var.get())
        self.lbl_selected.config(text=f"{count} selected")

    def select_all(self):
        for var, _ in self.check_vars:
            var.set(True)
        self._update_selected_count()

    def select_none(self):
        for var, _ in self.check_vars:
            var.set(False)
        self._update_selected_count()

    def invert_selection(self):
        for var, _ in self.check_vars:
            var.set(not var.get())
        self._update_selected_count()

    def on_go(self):
        selected = [(var, idx) for var, idx in self.check_vars if var.get()]
        if not selected:
            messagebox.showinfo("Nothing Selected", "Please check at least one conversation to export.")
            return

        output_dir = filedialog.askdirectory(title="Choose Export Folder")
        if not output_dir:
            return

        fmt = self.format_var.get()
        include_thinking = self.include_thinking_var.get()
        exported = []
        errors = []

        for var, idx in selected:
            conv = self.parser.conversations[idx]
            try:
                if fmt == "html":
                    path = ExportEngine.export_to_html(conv, output_dir, include_thinking)
                else:
                    path = ExportEngine.export_to_text(conv, output_dir, include_thinking)
                exported.append(path)
            except Exception as e:
                errors.append(f"{conv['name'][:40]}: {e}")

        # Report results
        msg = f"Exported {len(exported)} conversation(s) to:\n{output_dir}"
        if errors:
            msg += f"\n\n{len(errors)} error(s):\n" + "\n".join(errors[:5])

        messagebox.showinfo("Export Complete", msg)

        # Open the folder
        try:
            if sys.platform == "win32":
                os.startfile(output_dir)
            elif sys.platform == "darwin":
                os.system(f'open "{output_dir}"')
            else:
                os.system(f'xdg-open "{output_dir}"')
        except Exception:
            pass


if __name__ == "__main__":
    app = App()
    app.mainloop()
