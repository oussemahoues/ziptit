"""Desktop boundary: Windows clipboard, progress and cooperative cancellation.

No GUI is imported or created for normal command-line operations.
"""
import base64
import contextlib
import contextvars
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import threading


class OperationCancelled(ValueError):
    """An explicit cancellation; the current stage must not be published."""


_active = contextvars.ContextVar('zipit_progress', default=None)


@contextlib.contextmanager
def using_progress(state):
    token = _active.set(state)
    try:
        yield
    finally:
        _active.reset(token)


def active():
    return _active.get()


def checkpoint(phase=None, done=None, total=None):
    state = active()
    if state is not None:
        state.checkpoint(phase, done, total)


class ProgressState:
    """Worker-side state; UI thread owns all GUI objects and modal prompts."""
    def __init__(self):
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        self.latest = ('Preparing selection', None, None)
        self.requests = queue.Queue()

    def cancel(self):
        self.cancelled.set()

    def checkpoint(self, phase=None, done=None, total=None):
        if self.cancelled.is_set():
            raise OperationCancelled('Operation cancelled; unpublished staging output will be cleaned up.')
        if phase is not None or done is not None:
            with self.lock:
                label = phase if phase is not None else self.latest[0]
                self.latest = (label, done, total)

    def snapshot(self):
        with self.lock:
            return self.latest

    def request(self, kind, message):
        self.checkpoint()
        response = queue.Queue(maxsize=1)
        self.requests.put((kind, message, response))
        while True:
            self.checkpoint()
            try:
                value = response.get(timeout=0.1)
                break
            except queue.Empty:
                continue
        self.checkpoint()
        if isinstance(value, BaseException):
            raise value
        if kind == 'password' and value is None:
            raise OperationCancelled('Password entry cancelled.')
        return value


def ask_prompt(kind, message, parent, messagebox, simpledialog):
    """Keep the actual GUI prompt policy testable without creating a window."""
    if kind == 'password':
        return simpledialog.askstring('zipit - password', message, show='*', parent=parent)
    if kind == 'confirm':
        return messagebox.askyesno('zipit - Confirm scope', message,
                                   default=messagebox.NO, icon='warning', parent=parent)
    raise ValueError('Unknown desktop prompt type.')


def run_progress(operation):
    """Run one Explorer invocation with Tk on the main thread, work off it.

    operation receives hidden-password and explicit-confirmation callbacks.
    Cancellation never kills a worker or removes a published result.
    """
    try:
        import tkinter as tk
        from tkinter import ttk, messagebox, simpledialog
        root = tk.Tk()
    except Exception as exc:
        raise RuntimeError('Explorer progress window unavailable. Install Python Tcl/Tk or run zipit in a terminal.') from exc
    state = ProgressState()
    result = queue.Queue(maxsize=1)
    root.title('zipit - Archive operation')
    root.resizable(False, False)
    frame = ttk.Frame(root, padding=18)
    frame.pack(fill='both', expand=True)
    label = ttk.Label(frame, text='Preparing selection', width=56, wraplength=420)
    label.pack(anchor='w', pady=(0, 8))
    bar = ttk.Progressbar(frame, length=420, mode='indeterminate')
    bar.pack(fill='x')
    detail = ttk.Label(frame, text='')
    detail.pack(anchor='w', pady=(6, 12))
    def cancel():
        state.cancel()
        label.configure(text='Cancelling safely...')
        button.configure(state='disabled')
    button = ttk.Button(frame, text='Cancel', command=cancel)
    button.pack(anchor='e')
    root.protocol('WM_DELETE_WINDOW', cancel)
    bar.start(20)
    def work():
        try:
            with using_progress(state):
                value = operation(lambda msg: state.request('password', msg),
                                  lambda msg: state.request('confirm', msg))
            result.put((value, None))
        except BaseException as exc:
            result.put((None, exc))
    worker = threading.Thread(target=work, name='zipit-archive-worker', daemon=False)
    final = []
    mode = ['indeterminate']
    def poll():
        try:
            final.append(result.get_nowait())
        except queue.Empty:
            pass
        if final:
            root.quit()
            return
        # All modal prompts execute on the main/UI thread, not the worker.
        try:
            kind, message, response = state.requests.get_nowait()
        except queue.Empty:
            pass
        else:
            try:
                if state.cancelled.is_set():
                    value = OperationCancelled('Operation cancelled.')
                else:
                    value = ask_prompt(kind, message, root, messagebox, simpledialog)
            except Exception as exc:
                value = exc
            response.put(value)
        phase, done, total = state.snapshot()
        if not state.cancelled.is_set():
            label.configure(text=phase)
        desired = 'determinate' if total is not None and total > 0 else 'indeterminate'
        if mode[0] != desired:
            bar.stop()
            bar.configure(mode=desired)
            if desired == 'indeterminate':
                bar.start(20)
            mode[0] = desired
        if desired == 'determinate':
            percent = max(0, min(100, 100 * (done or 0) / total))
            bar.configure(maximum=100, value=percent)
            detail.configure(text=f'{percent:.0f}% of current item')
        else:
            detail.configure(text='Working; some filesystem operations may take time.')
        root.after(80, poll)
    def callback_error(*_):
        state.cancel()
        root.quit()
    root.report_callback_exception = callback_error
    worker.start()
    try:
        root.after(0, poll)
        root.mainloop()
    finally:
        # If GUI exits unexpectedly, request cooperative cancellation and join.
        if not final:
            state.cancel()
        worker.join()
        try:
            root.destroy()
        except tk.TclError:
            pass
    if not final:
        final.append(result.get())
    value, error = final[0]
    if error is not None:
        raise error
    return value


def copy_files(paths):
    """Set a real Windows file-drop clipboard, never a move/cut operation."""
    import sys
    if sys.platform != 'win32':
        raise RuntimeError('--copy-file requires a Windows desktop session.')
    values = [str(Path(path).absolute()) for path in paths]
    if not values or any(not Path(path).exists() for path in values):
        raise ValueError('File clipboard requires existing published output paths.')
    encoded = base64.b64encode(json.dumps(values, ensure_ascii=False).encode('utf-8')).decode('ascii')
    script = ("$ErrorActionPreference = 'Stop'\n"
              "Add-Type -AssemblyName System.Windows.Forms\n"
              "$paths = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('" + encoded + "')) | ConvertFrom-Json\n"
              "$files = New-Object System.Collections.Specialized.StringCollection\n"
              "foreach ($p in $paths) { [void]$files.Add([string]$p) }\n"
              "[System.Windows.Forms.Clipboard]::SetFileDropList($files)\n")
    exe = shutil.which('powershell.exe') or shutil.which('pwsh.exe')
    if exe is None:
        raise RuntimeError('PowerShell unavailable; copy the published output manually.')
    command = [exe, '-STA', '-NoProfile', '-NonInteractive', '-EncodedCommand',
               base64.b64encode(script.encode('utf-16-le')).decode('ascii')]
    try:
        subprocess.run(command, check=True, timeout=15, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError('Could not set Windows file clipboard; copy the published output manually.') from exc


def command_candidates(name):
    """Filesystem PATH candidates only; shell aliases/functions are not inspected."""
    import sys
    found, seen = [], set()
    suffixes = ['']
    if sys.platform == 'win32':
        suffixes += [ext for ext in os.environ.get('PATHEXT', '.COM;.EXE;.BAT;.CMD').split(';') if ext]
    for directory in os.environ.get('PATH', '').split(os.pathsep):
        if not directory:
            continue
        for suffix in suffixes:
            path = Path(directory.strip('"')) / (name + suffix)
            try:
                if not path.is_file() or (sys.platform != 'win32' and not os.access(path, os.X_OK)):
                    continue
                key = os.path.normcase(str(path.resolve()))
                if key not in seen:
                    found.append(str(path.absolute()))
                    seen.add(key)
            except OSError:
                continue
    return found
