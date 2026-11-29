"""
Stop/resume test with a REAL Ctrl+C (Windows CTRL_C_EVENT, exactly what the keyboard sends).

Run from any shell:  python tools/ctrlc_demo.py <db> <after_n_done> <log_file>
It opens its own console window, starts `python -m audit --db <db> run --workers 2` inside it,
waits until <after_n_done> dealers are done, then sends Ctrl+C to everything in that console
(the audit supervisor, its worker processes and Playwright's browser drivers), like a person
pressing Ctrl+C. All output goes to <log_file>.
"""
import ctypes
import os
import signal
import sqlite3
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe")

if len(sys.argv) == 4:                                   # outer call: re-launch in a NEW console window
    p = subprocess.Popen([PY, __file__, *sys.argv[1:], "inner"], cwd=ROOT,
                         creationflags=subprocess.CREATE_NEW_CONSOLE)
    sys.exit(p.wait())

db, after_n, log_path = sys.argv[1], int(sys.argv[2]), sys.argv[3]
# Windows passes an "ignore Ctrl+C" flag to child processes. Shells that launch programs with Ctrl+C
# disabled (like an automation tool's shell) would make the audit deaf to it, so re-enable it first;
# children inherit the setting. Then the helper itself ignores Ctrl+C with its own handler.
ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)
signal.signal(signal.SIGINT, lambda *a: None)
env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
with open(log_path, "w", encoding="utf-8") as log:
    def note(msg):
        log.write(f"### {time.strftime('%H:%M:%S')} {msg}\n")
        log.flush()
    run = subprocess.Popen([PY, "-m", "audit", "--db", db, "run", "--workers", "2"], cwd=ROOT,
                           stdout=log, stderr=subprocess.STDOUT, env=env)
    note(f"started audit run (pid {run.pid}); will press Ctrl+C after {after_n} dealers are done")
    while run.poll() is None:
        done = sqlite3.connect(db).execute("SELECT COUNT(*) FROM jobs WHERE status='done'").fetchone()[0]
        if done >= after_n:
            note(f"{done} done -> sending CTRL_C_EVENT to the console (same as pressing Ctrl+C)")
            ctypes.windll.kernel32.GenerateConsoleCtrlEvent(0, 0)   # 0 = CTRL_C_EVENT, group 0 = whole console
            break
        time.sleep(2)
    try:
        rc = run.wait(timeout=120)
        note(f"audit run exited with code {rc}")
    except subprocess.TimeoutExpired:
        note("audit run did not exit within 120 s after Ctrl+C -> killing it (this would be a FAIL)")
        run.kill()
