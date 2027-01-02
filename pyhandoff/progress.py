"""Refresh a single progress line on terminals with cursor support."""

from time import monotonic

from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn

from rich.text import Text

from .display import safe_text
from .i18n import tr


class ScanProgress:
    def __init__(self, console):
        self.console = console

        self.bar = Progress(
            SpinnerColumn(style="logo"),
            TextColumn("{task.description}", style="inspection", markup=False),
            BarColumn(bar_width=None, complete_style="structure", finished_style="success"),
            TextColumn("{task.fields[count]}", style="number", markup=False),
            TimeElapsedColumn(),
            console=console, transient=True, refresh_per_second=6,
            redirect_stdout=False, redirect_stderr=False,
        )
        self.task = self.bar.add_task(tr("Scanning Python files..."), total=None, count="")

    def __enter__(self):
        self.bar.start()
        return self

    def __exit__(self, *exc):
        self.bar.stop()

    def stage(self, label):
        self.bar.remove_task(self.task)
        self.task = self.bar.add_task(tr(label), total=None, count="")

    def update(self, label, done, total, path):
        if done == 0:
            self.bar.reset(self.task, total=total, description=tr(label), count="")
        percent = done * 100 // total if total else 100
        count = f"{done}/{total}  {percent}%"
        if path and self.console.width >= 88:
            count += "  " + safe_text(path.name)[:24]
        self.bar.update(self.task, completed=done, count=count)
        if done == total:
            self.bar.refresh()

class LineProgress:
    """Use carriage returns in PyCharm Run without requiring cursor addressing."""

    def __init__(self, console):
        self.console = console
        self.width = max(1, min(console.width - 1, 76))
        self.next_update = 0
        self.finished = ""

    def __enter__(self):
        self.stage("Scanning Python files...")
        return self

    def __exit__(self, exc_type, *_):
        if not exc_type and self.finished:
            self.write(self.finished, final=True)
        else:
            self.write("", final=True)

    def write(self, message, final=False):
        line = Text(message)
        line.truncate(self.width, pad=True)
        stream = self.console.file
        stream.write("\r" + line.plain + ("\n" if final else ""))
        stream.flush()

    def stage(self, label):
        self.write(tr(label))

    def update(self, label, done, total, path):
        now = monotonic()
        if done in (0, total) or now >= self.next_update:
            self.next_update = now + 0.15
            filled = 20 * done // total if total else 20
            percent = done * 100 // total if total else 100
            bar = "=" * filled + " " * (20 - filled)
            self.write(f"{tr(label)}  {done}/{total}  {percent}%  [{bar}]")
            if done == total:
                self.finished = f"{tr('Completed')}  {total}/{total}  100%  [{bar}]"
