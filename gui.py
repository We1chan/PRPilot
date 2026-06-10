from __future__ import annotations

import ctypes
import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

try:
    from markdown_it import MarkdownIt
    from mdit_py_plugins.tasklists import tasklists_plugin
    from tkinterweb import HtmlFrame
except ImportError:
    MarkdownIt = None  # type: ignore[assignment]
    tasklists_plugin = None  # type: ignore[assignment]
    HtmlFrame = None  # type: ignore[assignment]


APP_DIR = Path(__file__).resolve().parent
AGENT_SCRIPT = APP_DIR / "agent_client.py"
SAMPLE_INPUT = APP_DIR / "data" / "sample_input.txt"
ENV_FILE = APP_DIR / ".env"
ENV_EXAMPLE = APP_DIR / ".env.example"
ENV_KEYS = ("OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL", "GITHUB_TOKEN")
VENV_PYTHON = APP_DIR / ".venv" / "Scripts" / "python.exe"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-v4-flash"
GUI_FINAL_BEGIN = "__PRPILOT_FINAL_BEGIN__"
GUI_FINAL_END = "__PRPILOT_FINAL_END__"
REPORT_CSS = """
<style>
  :root {
    color-scheme: light;
  }
  body {
    margin: 0;
    padding: 28px 32px;
    color: #142033;
    background: #ffffff;
    font-family: "Microsoft YaHei UI", "Segoe UI", Arial, sans-serif;
    font-size: 18px;
    line-height: 1.62;
  }
  h1, h2, h3 {
    margin: 1.05em 0 0.55em;
    line-height: 1.25;
    color: #0f172a;
  }
  h1 {
    font-size: 34px;
    color: #1d4ed8;
    border-bottom: 2px solid #dbeafe;
    padding-bottom: 10px;
  }
  h2 {
    font-size: 26px;
    color: #1d4ed8;
  }
  h3 {
    font-size: 22px;
    color: #334155;
  }
  p {
    margin: 0.55em 0;
  }
  ul, ol {
    margin: 0.45em 0 0.95em 1.55em;
    padding: 0;
  }
  li {
    margin: 0.24em 0;
  }
  strong {
    font-weight: 700;
    color: #0f172a;
  }
  a {
    color: #2563eb;
    text-decoration: none;
  }
  blockquote {
    margin: 1em 0;
    padding: 12px 16px;
    border-left: 5px solid #60a5fa;
    background: #eff6ff;
    color: #334155;
  }
  code {
    padding: 2px 6px;
    border-radius: 4px;
    background: #e2e8f0;
    color: #0f172a;
    font-family: Consolas, "Cascadia Mono", monospace;
    font-size: 0.94em;
  }
  pre {
    overflow-x: auto;
    margin: 1em 0;
    padding: 14px 16px;
    border-radius: 6px;
    background: #0f172a;
    color: #e5edf7;
  }
  pre code {
    padding: 0;
    background: transparent;
    color: inherit;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    margin: 1.1em 0 1.35em;
    font-size: 17px;
  }
  th {
    background: #dbeafe;
    color: #0f172a;
    font-weight: 700;
  }
  th, td {
    border: 1px solid #cbd5e1;
    padding: 10px 12px;
    vertical-align: top;
  }
  tr:nth-child(even) td {
    background: #f8fafc;
  }
  hr {
    border: 0;
    border-top: 1px solid #cbd5e1;
    margin: 1.2em 0;
  }
</style>
"""


def enable_high_dpi() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


class PRPilotGUI(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("PRPilot MCP Agent")
        self.geometry("1500x900")
        self.minsize(1280, 780)
        self.configure(bg="#edf2f7")
        self.tk.call("tk", "scaling", 1.7)

        self.output_queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self.process: subprocess.Popen[str] | None = None
        self.report_markdown = ""
        self.report_is_html = HtmlFrame is not None and MarkdownIt is not None
        self.markdown = None
        if MarkdownIt is not None:
            self.markdown = MarkdownIt("commonmark", {"html": False}).enable("table").enable("strikethrough")
            if tasklists_plugin is not None:
                self.markdown.use(tasklists_plugin)

        self._configure_style()
        self._build_ui()
        self._ensure_env_hint()
        self.after(100, self._drain_output_queue)

    def _configure_style(self) -> None:
        self.colors = {
            "bg": "#edf2f7",
            "panel": "#ffffff",
            "panel_soft": "#f8fafc",
            "text": "#142033",
            "muted": "#64748b",
            "border": "#d9e2ef",
            "primary": "#2563eb",
            "primary_hover": "#1d4ed8",
            "danger": "#dc2626",
            "code_bg": "#0f172a",
            "code_fg": "#e5edf7",
        }

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", font=("Microsoft YaHei UI", 12))
        style.configure("Card.TFrame", background=self.colors["panel"], relief="flat")
        style.configure("Soft.TFrame", background=self.colors["panel_soft"], relief="flat")
        style.configure("Header.TFrame", background="#111827")
        style.configure("Title.TLabel", background="#111827", foreground="#ffffff", font=("Microsoft YaHei UI", 28, "bold"))
        style.configure("Subtitle.TLabel", background="#111827", foreground="#cbd5e1", font=("Microsoft YaHei UI", 14))
        style.configure("CardTitle.TLabel", background=self.colors["panel"], foreground=self.colors["text"], font=("Microsoft YaHei UI", 17, "bold"))
        style.configure("Muted.TLabel", background=self.colors["panel"], foreground=self.colors["muted"])
        style.configure("Status.TLabel", background=self.colors["bg"], foreground=self.colors["muted"])
        style.configure("Primary.TButton", background=self.colors["primary"], foreground="#ffffff", padding=(18, 12), borderwidth=0)
        style.map("Primary.TButton", background=[("active", self.colors["primary_hover"]), ("disabled", "#94a3b8")])
        style.configure("Secondary.TButton", background="#e2e8f0", foreground=self.colors["text"], padding=(16, 11), borderwidth=0)
        style.map("Secondary.TButton", background=[("active", "#cbd5e1")])
        style.configure("Danger.TButton", background="#fee2e2", foreground=self.colors["danger"], padding=(16, 11), borderwidth=0)
        style.map("Danger.TButton", background=[("active", "#fecaca")])
        style.configure(
            "TEntry",
            fieldbackground="#ffffff",
            bordercolor=self.colors["border"],
            lightcolor=self.colors["border"],
            darkcolor=self.colors["border"],
            padding=8,
        )

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1, minsize=860)
        self.grid_rowconfigure(1, weight=1)

        header = ttk.Frame(self, style="Header.TFrame", padding=(34, 26))
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        header.grid_columnconfigure(0, weight=1)
        ttk.Label(header, text="PRPilot MCP Agent", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(header, text="GitHub PR 状态、CI、Review、本地 Git 一屏分析", style="Subtitle.TLabel").grid(row=1, column=0, sticky="w", pady=(5, 0))

        left = ttk.Frame(self, style="Card.TFrame", padding=26)
        left.grid(row=1, column=0, sticky="nsew", padx=(28, 14), pady=28)
        left.configure(width=540)
        left.grid_propagate(False)
        left.grid_columnconfigure(0, weight=1)

        ttk.Label(left, text="分析输入", style="CardTitle.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(left, text="填写 PR 链接和本地仓库路径，也可以直接运行 demo。", style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(4, 16))

        ttk.Label(left, text="GitHub PR URL", style="Muted.TLabel").grid(row=2, column=0, sticky="w")
        self.pr_url_var = tk.StringVar(value="https://github.com/MaaAssistantArknights/MaaAssistantArknights/pull/16841")
        ttk.Entry(left, textvariable=self.pr_url_var, width=44).grid(row=3, column=0, sticky="ew", pady=(8, 16))

        ttk.Label(left, text="本地仓库路径", style="Muted.TLabel").grid(row=4, column=0, sticky="w")
        path_row = ttk.Frame(left, style="Card.TFrame")
        path_row.grid(row=5, column=0, sticky="ew", pady=(6, 14))
        path_row.grid_columnconfigure(0, weight=1)
        self.repo_path_var = tk.StringVar(value=r"D:\Coding\MAAdev\MaaAssistantArknights")
        ttk.Entry(path_row, textvariable=self.repo_path_var).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ttk.Button(path_row, text="浏览", style="Secondary.TButton", command=self._browse_repo).grid(row=0, column=1)

        ttk.Label(left, text="附加说明", style="Muted.TLabel").grid(row=6, column=0, sticky="w")
        self.notes = tk.Text(
            left,
            height=8,
            wrap="word",
            bd=0,
            padx=12,
            pady=10,
            bg="#f8fafc",
            fg=self.colors["text"],
            insertbackground=self.colors["primary"],
            font=("Microsoft YaHei UI", 12),
        )
        self.notes.grid(row=7, column=0, sticky="ew", pady=(6, 16))
        self.notes.insert("1.0", "请给出面向开源新手的下一步建议。")

        button_row = ttk.Frame(left, style="Card.TFrame")
        button_row.grid(row=8, column=0, sticky="ew")
        button_row.grid_columnconfigure(0, weight=1)
        button_row.grid_columnconfigure(1, weight=1)
        ttk.Button(button_row, text="开始分析", style="Primary.TButton", command=self._start_analysis).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ttk.Button(button_row, text="运行 Demo", style="Secondary.TButton", command=self._run_demo).grid(row=0, column=1, sticky="ew")

        utility_row = ttk.Frame(left, style="Card.TFrame")
        utility_row.grid(row=9, column=0, sticky="ew", pady=(10, 0))
        utility_row.grid_columnconfigure(0, weight=1)
        utility_row.grid_columnconfigure(1, weight=1)
        utility_row.grid_columnconfigure(2, weight=1)
        ttk.Button(utility_row, text="停止", style="Danger.TButton", command=self._stop_process).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ttk.Button(utility_row, text="API 配置", style="Secondary.TButton", command=self._show_config_dialog).grid(row=0, column=1, sticky="ew", padx=(0, 8))
        ttk.Button(utility_row, text="打开 .env", style="Secondary.TButton", command=self._open_env).grid(row=0, column=2, sticky="ew")

        hint = ttk.Frame(left, style="Soft.TFrame", padding=16)
        hint.grid(row=10, column=0, sticky="ew", pady=(18, 0))
        ttk.Label(
            hint,
            text="提示：使用 DeepSeek 时，在 API 配置里点 DeepSeek 预设，然后填入你的 API Key 并保存。",
            background=self.colors["panel_soft"],
            foreground=self.colors["muted"],
            wraplength=450,
            justify="left",
        ).grid(row=0, column=0, sticky="w")

        right = ttk.Frame(self, style="Card.TFrame", padding=26)
        right.grid(row=1, column=1, sticky="nsew", padx=(14, 28), pady=28)
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=5)
        right.grid_rowconfigure(3, weight=1)

        report_header = ttk.Frame(right, style="Card.TFrame")
        report_header.grid(row=0, column=0, sticky="ew")
        report_header.grid_columnconfigure(0, weight=1)
        ttk.Label(report_header, text="最终回复", style="CardTitle.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(report_header, text="复制回复", style="Secondary.TButton", command=self._copy_report).grid(row=0, column=1, padx=(8, 0))

        report_frame = tk.Frame(right, bg="#ffffff", bd=1, highlightthickness=1, highlightbackground=self.colors["border"])
        report_frame.grid(row=1, column=0, sticky="nsew", pady=(14, 18))
        report_frame.grid_columnconfigure(0, weight=1)
        report_frame.grid_rowconfigure(0, weight=1)

        if self.report_is_html:
            self.report = HtmlFrame(
                report_frame,
                messages_enabled=False,
                vertical_scrollbar=True,
                horizontal_scrollbar=False,
                stylesheets_enabled=True,
                images_enabled=False,
                javascript_enabled=False,
                selection_enabled=True,
                fontscale=1.15,
            )
            self.report.grid(row=0, column=0, sticky="nsew")
        else:
            self.report = tk.Text(
                report_frame,
                height=25,
                wrap="word",
                bd=0,
                padx=24,
                pady=20,
                bg="#ffffff",
                fg=self.colors["text"],
                insertbackground=self.colors["primary"],
                selectbackground="#bfdbfe",
                font=("Microsoft YaHei UI", 12),
            )
            self.report.grid(row=0, column=0, sticky="nsew")
            report_scrollbar = ttk.Scrollbar(report_frame, command=self.report.yview)
            report_scrollbar.grid(row=0, column=1, sticky="ns")
            self.report.configure(yscrollcommand=report_scrollbar.set)
            self._configure_report_tags()
        self._render_markdown("等待模型最终回复。")

        log_header = ttk.Frame(right, style="Card.TFrame")
        log_header.grid(row=2, column=0, sticky="ew")
        log_header.grid_columnconfigure(0, weight=1)
        ttk.Label(log_header, text="运行日志", style="CardTitle.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(log_header, text="复制日志", style="Secondary.TButton", command=self._copy_output).grid(row=0, column=1, padx=(8, 0))
        ttk.Button(log_header, text="清空", style="Secondary.TButton", command=self._clear_output).grid(row=0, column=2, padx=(8, 0))

        output_frame = tk.Frame(right, bg=self.colors["code_bg"], bd=0)
        output_frame.grid(row=3, column=0, sticky="nsew", pady=(14, 0))
        output_frame.grid_columnconfigure(0, weight=1)
        output_frame.grid_rowconfigure(0, weight=1)

        self.output = tk.Text(
            output_frame,
            height=5,
            wrap="word",
            bd=0,
            padx=22,
            pady=20,
            bg=self.colors["code_bg"],
            fg=self.colors["code_fg"],
            insertbackground="#93c5fd",
            selectbackground="#334155",
            font=("Consolas", 12),
        )
        self.output.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(output_frame, command=self.output.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.output.configure(yscrollcommand=scrollbar.set)
        self.output.tag_configure("info", foreground="#93c5fd")
        self.output.tag_configure("ok", foreground="#86efac")
        self.output.tag_configure("err", foreground="#fca5a5")
        self.output.tag_configure("normal", foreground=self.colors["code_fg"])

        self.status_var = tk.StringVar(value="就绪")
        ttk.Label(self, textvariable=self.status_var, style="Status.TLabel").grid(row=2, column=0, columnspan=2, sticky="ew", padx=28, pady=(0, 18))
        self._append_output("PRPilot GUI 已就绪。\n", "info")

    def _configure_report_tags(self) -> None:
        self.report.tag_configure("body", font=("Microsoft YaHei UI", 12), foreground=self.colors["text"], spacing3=5)
        self.report.tag_configure("bold", font=("Microsoft YaHei UI", 12, "bold"), foreground=self.colors["text"])
        self.report.tag_configure("h1", font=("Microsoft YaHei UI", 22, "bold"), foreground="#0f172a", spacing1=9, spacing3=14)
        self.report.tag_configure("h2", font=("Microsoft YaHei UI", 18, "bold"), foreground="#1d4ed8", spacing1=11, spacing3=8)
        self.report.tag_configure("h3", font=("Microsoft YaHei UI", 15, "bold"), foreground="#334155", spacing1=9, spacing3=6)
        self.report.tag_configure("list", lmargin1=28, lmargin2=56, spacing3=4)
        self.report.tag_configure("quote", foreground="#475569", background="#f1f5f9", lmargin1=22, lmargin2=22, spacing1=6, spacing3=6)
        self.report.tag_configure("code", font=("Consolas", 12), foreground="#0f172a", background="#e2e8f0", lmargin1=22, lmargin2=22, spacing1=4, spacing3=4)
        self.report.tag_configure("table_header", font=("Consolas", 12, "bold"), foreground="#0f172a", background="#dbeafe", spacing1=4, spacing3=3)
        self.report.tag_configure("table_row", font=("Consolas", 12), foreground="#0f172a", background="#ffffff", spacing3=2)
        self.report.tag_configure("table_row_alt", font=("Consolas", 12), foreground="#0f172a", background="#f8fafc", spacing3=2)
        self.report.tag_configure("table_rule", font=("Consolas", 12), foreground="#94a3b8", background="#f1f5f9", spacing3=3)

    def _render_markdown(self, markdown: str) -> None:
        self.report_markdown = markdown
        if self.report_is_html:
            html = self._markdown_to_html(markdown)
            self.report.load_html(html)
            return

        self.report.delete("1.0", "end")
        in_code_block = False
        lines = markdown.splitlines()
        index = 0
        while index < len(lines):
            raw_line = lines[index]
            line = raw_line.rstrip()
            stripped = line.strip()

            if stripped.startswith("```"):
                in_code_block = not in_code_block
                index += 1
                continue
            if in_code_block:
                self.report.insert("end", line + "\n", ("code",))
                index += 1
                continue
            if self._starts_markdown_table(lines, index):
                index = self._render_table(lines, index)
                continue
            if not stripped:
                self.report.insert("end", "\n", ("body",))
                index += 1
                continue
            if stripped == "---":
                self.report.insert("end", "────────────────────────\n", ("quote",))
                index += 1
                continue

            if stripped.startswith("# "):
                self.report.insert("end", stripped[2:].strip() + "\n", ("h1",))
            elif stripped.startswith("## "):
                self.report.insert("end", stripped[3:].strip() + "\n", ("h2",))
            elif stripped.startswith("### "):
                self.report.insert("end", stripped[4:].strip() + "\n", ("h3",))
            elif stripped.startswith(">"):
                self._insert_inline(stripped[1:].strip() + "\n", ("quote",))
            elif stripped.startswith(("- ", "* ")):
                self.report.insert("end", "• ", ("list", "body"))
                self._insert_inline(stripped[2:].strip() + "\n", ("list", "body"))
            elif re.match(r"^\d+\.\s+", stripped):
                number, text = stripped.split(".", 1)
                self.report.insert("end", f"{number}. ", ("list", "body"))
                self._insert_inline(text.strip() + "\n", ("list", "body"))
            else:
                self._insert_inline(stripped + "\n", ("body",))
            index += 1
        self.report.see("1.0")

    def _markdown_to_html(self, markdown: str) -> str:
        body = self.markdown.render(markdown) if self.markdown is not None else self._escape_html(markdown)
        return (
            "<!doctype html><html><head><meta charset=\"utf-8\">"
            f"{REPORT_CSS}"
            "</head><body>"
            f"{body}"
            "</body></html>"
        )

    def _escape_html(self, text: str) -> str:
        return (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\n", "<br>")
        )

    def _starts_markdown_table(self, lines: list[str], index: int) -> bool:
        if index + 1 >= len(lines):
            return False
        return self._is_table_row(lines[index]) and self._is_table_separator(lines[index + 1])

    def _is_table_row(self, line: str) -> bool:
        stripped = line.strip()
        return "|" in stripped and len(self._split_table_row(stripped)) >= 2

    def _is_table_separator(self, line: str) -> bool:
        cells = self._split_table_row(line)
        if len(cells) < 2:
            return False
        return all(re.fullmatch(r":?-{3,}:?", cell.strip()) for cell in cells)

    def _split_table_row(self, line: str) -> list[str]:
        stripped = line.strip()
        if stripped.startswith("|"):
            stripped = stripped[1:]
        if stripped.endswith("|"):
            stripped = stripped[:-1]
        return [cell.strip() for cell in stripped.split("|")]

    def _render_table(self, lines: list[str], index: int) -> int:
        header = [self._plain_inline(cell) for cell in self._split_table_row(lines[index])]
        rows: list[list[str]] = []
        cursor = index + 2
        while cursor < len(lines) and self._is_table_row(lines[cursor]):
            rows.append([self._plain_inline(cell) for cell in self._split_table_row(lines[cursor])])
            cursor += 1

        column_count = max(len(header), *(len(row) for row in rows)) if rows else len(header)
        header = self._normalize_table_row(header, column_count)
        rows = [self._normalize_table_row(row, column_count) for row in rows]
        widths = self._table_widths(header, rows)

        self.report.insert("end", "\n", ("body",))
        self.report.insert("end", self._format_table_row(header, widths) + "\n", ("table_header",))
        self.report.insert("end", self._format_table_rule(widths) + "\n", ("table_rule",))
        for row_index, row in enumerate(rows):
            tag = "table_row_alt" if row_index % 2 else "table_row"
            self.report.insert("end", self._format_table_row(row, widths) + "\n", (tag,))
        self.report.insert("end", "\n", ("body",))
        return cursor

    def _normalize_table_row(self, row: list[str], column_count: int) -> list[str]:
        return [*row, *([""] * (column_count - len(row)))]

    def _table_widths(self, header: list[str], rows: list[list[str]]) -> list[int]:
        widths: list[int] = []
        for column in range(len(header)):
            values = [header[column], *(row[column] for row in rows)]
            width = max(self._display_len(value) for value in values)
            widths.append(max(8, min(width, 34)))
        return widths

    def _format_table_row(self, row: list[str], widths: list[int]) -> str:
        cells = [self._pad_display(self._truncate_display(cell, width), width) for cell, width in zip(row, widths)]
        return "  " + " │ ".join(cells)

    def _format_table_rule(self, widths: list[int]) -> str:
        return "  " + "─┼─".join("─" * width for width in widths)

    def _plain_inline(self, text: str) -> str:
        text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
        text = re.sub(r"`(.*?)`", r"\1", text)
        text = re.sub(r"\[(.*?)\]\((.*?)\)", r"\1", text)
        return text.strip()

    def _display_len(self, text: str) -> int:
        return sum(2 if ord(char) > 127 else 1 for char in text)

    def _truncate_display(self, text: str, width: int) -> str:
        result = ""
        used = 0
        for char in text:
            char_width = 2 if ord(char) > 127 else 1
            if used + char_width > width:
                return result.rstrip() + "…"
            result += char
            used += char_width
        return result

    def _pad_display(self, text: str, width: int) -> str:
        padding = max(0, width - self._display_len(text))
        return text + (" " * padding)

    def _insert_inline(self, text: str, base_tags: tuple[str, ...]) -> None:
        parts = re.split(r"(\*\*.*?\*\*|`.*?`)", text)
        for part in parts:
            if not part:
                continue
            if part.startswith("**") and part.endswith("**") and len(part) >= 4:
                self.report.insert("end", part[2:-2], (*base_tags, "bold"))
            elif part.startswith("`") and part.endswith("`") and len(part) >= 2:
                self.report.insert("end", part[1:-1], (*base_tags, "code"))
            else:
                self.report.insert("end", part, base_tags)

    def _ensure_env_hint(self) -> None:
        if not ENV_FILE.exists() and ENV_EXAMPLE.exists():
            try:
                ENV_FILE.write_text(ENV_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
                self._append_output("已从 .env.example 创建 .env，请先配置 API Key 或兼容服务地址。\n", "info")
            except OSError as exc:
                self._append_output(f"创建 .env 失败：{exc}\n", "err")
        config = self._read_env()
        if not config.get("OPENAI_API_KEY") and not config.get("OPENAI_BASE_URL"):
            self._append_output("当前缺少 OPENAI_API_KEY 或 OPENAI_BASE_URL。点击左侧“API 配置”填写后再运行。\n", "info")

    def _browse_repo(self) -> None:
        path = filedialog.askdirectory(title="选择本地 Git 仓库")
        if path:
            self.repo_path_var.set(path)

    def _open_env(self) -> None:
        if not ENV_FILE.exists() and ENV_EXAMPLE.exists():
            ENV_FILE.write_text(ENV_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
        try:
            os.startfile(str(ENV_FILE))
        except OSError as exc:
            messagebox.showerror("打开失败", str(exc))

    def _read_env(self) -> dict[str, str]:
        config = {key: "" for key in ENV_KEYS}
        if ENV_FILE.exists():
            for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or "=" not in stripped:
                    continue
                key, value = stripped.split("=", 1)
                key = key.strip()
                if key in config:
                    config[key] = value.strip().strip('"').strip("'")
        for key in ENV_KEYS:
            if not config[key]:
                config[key] = os.getenv(key, "").strip()
        if not config["OPENAI_MODEL"]:
            config["OPENAI_MODEL"] = "gpt-4o-mini"
        return config

    def _write_env(self, config: dict[str, str]) -> None:
        lines = [f"{key}={config.get(key, '').strip()}" for key in ENV_KEYS]
        ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def _show_config_dialog(self) -> None:
        config = self._read_env()
        dialog = tk.Toplevel(self)
        dialog.title("API 配置")
        dialog.geometry("700x420")
        dialog.resizable(False, False)
        dialog.configure(bg=self.colors["panel"])
        dialog.transient(self)
        dialog.grab_set()

        body = ttk.Frame(dialog, style="Card.TFrame", padding=24)
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(1, weight=1)

        ttk.Label(body, text="API 配置", style="CardTitle.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(
            body,
            text="DeepSeek 也按 OpenAI-compatible 方式填写：API Key + Base URL + Model。",
            style="Muted.TLabel",
            wraplength=640,
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 18))

        labels = {
            "OPENAI_API_KEY": "OpenAI API Key",
            "OPENAI_BASE_URL": "Base URL",
            "OPENAI_MODEL": "Model",
            "GITHUB_TOKEN": "GitHub Token",
        }
        entries: dict[str, ttk.Entry] = {}
        for index, key in enumerate(ENV_KEYS, start=2):
            ttk.Label(body, text=labels[key], style="Muted.TLabel").grid(row=index, column=0, sticky="w", padx=(0, 12), pady=6)
            entry = ttk.Entry(body, show="*" if key in {"OPENAI_API_KEY", "GITHUB_TOKEN"} else "")
            entry.insert(0, config.get(key, ""))
            entry.grid(row=index, column=1, sticky="ew", pady=6)
            entries[key] = entry

        buttons = ttk.Frame(body, style="Card.TFrame")
        buttons.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(18, 0))
        buttons.grid_columnconfigure(0, weight=1)
        buttons.grid_columnconfigure(1, weight=1)
        buttons.grid_columnconfigure(2, weight=1)

        def use_deepseek() -> None:
            entries["OPENAI_BASE_URL"].delete(0, "end")
            entries["OPENAI_BASE_URL"].insert(0, DEEPSEEK_BASE_URL)
            entries["OPENAI_MODEL"].delete(0, "end")
            entries["OPENAI_MODEL"].insert(0, DEEPSEEK_MODEL)
            self.status_var.set("已填入 DeepSeek 预设")

        def save() -> None:
            new_config = {key: entries[key].get().strip() for key in ENV_KEYS}
            if not new_config["OPENAI_MODEL"]:
                new_config["OPENAI_MODEL"] = "gpt-4o-mini"
            self._write_env(new_config)
            self._append_output("API 配置已保存到 .env。\n", "ok")
            self.status_var.set("API 配置已保存")
            dialog.destroy()

        ttk.Button(buttons, text="DeepSeek 预设", style="Secondary.TButton", command=use_deepseek).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ttk.Button(buttons, text="保存配置", style="Primary.TButton", command=save).grid(row=0, column=1, sticky="ew", padx=(0, 8))
        ttk.Button(buttons, text="取消", style="Secondary.TButton", command=dialog.destroy).grid(row=0, column=2, sticky="ew")

    def _build_question(self) -> str:
        pr_url = self.pr_url_var.get().strip()
        repo_path = self.repo_path_var.get().strip()
        notes = self.notes.get("1.0", "end").strip()
        parts: list[str] = []
        if pr_url:
            parts.append(f"分析 {pr_url}")
        if repo_path:
            parts.append(f"本地仓库路径是 {repo_path}")
        if notes:
            parts.append(notes)
        return "\n".join(parts).strip()

    def _start_analysis(self) -> None:
        question = self._build_question()
        if not question:
            messagebox.showwarning("缺少输入", "请填写 PR URL、本地仓库路径或附加说明。")
            return
        self._run_agent([question])

    def _run_demo(self) -> None:
        if SAMPLE_INPUT.exists():
            self._append_output("\n使用 data/sample_input.txt 运行 demo。\n", "info")
        self._run_agent(["--demo"])

    def _run_agent(self, args: list[str]) -> None:
        if self.process and self.process.poll() is None:
            messagebox.showinfo("正在运行", "当前已有分析任务在运行，请先停止或等待完成。")
            return
        config = self._read_env()
        if not config.get("OPENAI_API_KEY") and not config.get("OPENAI_BASE_URL"):
            self._append_output("\n缺少 API 配置：请点击“API 配置”，填写 OPENAI_API_KEY 或 OPENAI_BASE_URL 后再运行。\n", "err")
            self.status_var.set("缺少 API 配置")
            self._show_config_dialog()
            return

        self._append_output("\n========== New Run ==========\n", "info")
        self._render_markdown("等待模型最终回复。")
        self.status_var.set("运行中...")

        worker = threading.Thread(target=self._subprocess_worker, args=(args,), daemon=True)
        worker.start()

    def _subprocess_worker(self, args: list[str]) -> None:
        python_exe = str(VENV_PYTHON) if VENV_PYTHON.exists() else sys.executable
        command = [python_exe, str(AGENT_SCRIPT), *args]
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PRPILOT_GUI"] = "1"
        try:
            self.process = subprocess.Popen(
                command,
                cwd=str(APP_DIR),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
                creationflags=creationflags,
            )
        except OSError as exc:
            self.output_queue.put(("err", f"启动失败：{exc}\n"))
            self.output_queue.put(("done", "启动失败"))
            return

        assert self.process.stdout is not None
        capturing_final = False
        final_lines: list[str] = []
        for line in self.process.stdout:
            marker = line.strip()
            if marker == GUI_FINAL_BEGIN:
                capturing_final = True
                final_lines = []
                continue
            if marker == GUI_FINAL_END:
                capturing_final = False
                self.output_queue.put(("final", "\n".join(final_lines).strip()))
                continue
            if capturing_final:
                final_lines.append(line.rstrip("\n"))
                continue

            tag = "normal"
            if "[MCP" in line or "PRPilot" in line:
                tag = "ok"
            if "error" in line.lower() or "traceback" in line.lower() or "失败" in line:
                tag = "err"
            self.output_queue.put((tag, line))

        return_code = self.process.wait()
        if capturing_final and final_lines:
            self.output_queue.put(("final", "\n".join(final_lines).strip()))
        if return_code == 0:
            self.output_queue.put(("done", "分析完成"))
        else:
            self.output_queue.put(("done", f"进程退出码：{return_code}"))

    def _stop_process(self) -> None:
        if self.process and self.process.poll() is None:
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/PID", str(self.process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    shell=False,
                )
            else:
                self.process.terminate()
            self._append_output("\n已请求停止当前分析任务。\n", "err")
            self.status_var.set("正在停止...")
        else:
            self.status_var.set("没有正在运行的任务")

    def _drain_output_queue(self) -> None:
        try:
            while True:
                tag, text = self.output_queue.get_nowait()
                if tag == "done":
                    self.status_var.set(text)
                    self.process = None
                elif tag == "final":
                    self._render_markdown(text or "模型没有返回最终回复。")
                else:
                    self._append_output(text, tag)
        except queue.Empty:
            pass
        self.after(100, self._drain_output_queue)

    def _append_output(self, text: str, tag: str = "normal") -> None:
        self.output.configure(state="normal")
        self.output.insert("end", text, tag)
        self.output.see("end")

    def _copy_output(self) -> None:
        text = self.output.get("1.0", "end").strip()
        self.clipboard_clear()
        self.clipboard_append(text)
        self.status_var.set("日志已复制")

    def _copy_report(self) -> None:
        text = self.report_markdown.strip()
        if not text and not self.report_is_html:
            text = self.report.get("1.0", "end").strip()
        self.clipboard_clear()
        self.clipboard_append(text)
        self.status_var.set("最终回复已复制")

    def _clear_output(self) -> None:
        self.output.delete("1.0", "end")
        self._render_markdown("等待模型最终回复。")
        self.status_var.set("输出已清空")


def main() -> None:
    enable_high_dpi()
    app = PRPilotGUI()
    app.mainloop()


if __name__ == "__main__":
    main()
