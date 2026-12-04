"""Fail-closed macOS runner for calibration's Python acceptance tests."""

import json
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile


class IsolationUnavailable(RuntimeError):
    pass


# Trusted startup runs before the test directory goes on sys.path.
_BOOTSTRAP = """
import ctypes
import resource
import runpy
import sys

# Darwin maps a large shared region. Cap additional address space above this process's startup size.
lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
task = ctypes.c_uint.in_dll(lib, "mach_task_self_")
info = (ctypes.c_uint64 * 16)()
count = ctypes.c_uint(ctypes.sizeof(info) // ctypes.sizeof(ctypes.c_int))
if lib.task_info(task, 20, ctypes.byref(info), ctypes.byref(count)) != 0:
    raise RuntimeError("Cannot bound calibration process memory")
for limit, value in (
    (resource.RLIMIT_CPU, 3),
    (resource.RLIMIT_AS, info[0] + 128 * 1024**2),
    (resource.RLIMIT_FSIZE, 0),
    (resource.RLIMIT_NOFILE, 32),
    (resource.RLIMIT_CORE, 0),
):
    _, hard = resource.getrlimit(limit)
    if hard != resource.RLIM_INFINITY:
        value = min(value, hard)
    resource.setrlimit(limit, (value, value))

sys.path.insert(0, sys.argv[1])
runpy.run_path(sys.argv[2], run_name="__main__")
"""


def run_isolated(workdir: Path, script: str, timeout=10) -> bool:
    """Run with only test/runtime reads, no writes or network, and bounded resources."""
    sandbox = Path("/usr/bin/sandbox-exec")
    if sys.platform != "darwin" or not sandbox.is_file():
        raise IsolationUnavailable("Calibration requires the macOS Python sandbox")
    workdir = workdir.resolve()
    runtime = Path(sys.base_prefix).resolve()
    python = Path(sys.executable).resolve()
    stdlib = Path(sysconfig.get_path("stdlib")).resolve()
    path = json.dumps
    profile = f"""
    (version 1)
    (deny default)
    (allow process-exec (literal {path(str(python))}))
    ; dyld opens the root directory during startup. This literal does not grant access to its children.
    (allow file-read*
        (literal "/")
        (subpath {path(str(workdir))})
        (subpath {path(str(stdlib))})
        (literal {path(str(python))})
        (literal {path(str(runtime / "Python"))})
        (literal {path(str(runtime / "lib" / ("libpython" + sysconfig.get_python_version() + ".dylib")))})
        (subpath "/usr/lib")
        (subpath "/System/Library"))
    (deny file-read-data (subpath {path(str(stdlib / "site-packages"))}))
    (allow sysctl-read)
    """
    try:
        done = subprocess.run(
            [str(sandbox), "-p", profile, str(python), "-I", "-S", "-B", "-c", _BOOTSTRAP, str(workdir), script],
            cwd=workdir, env={}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=timeout, check=False, close_fds=True,
        )
    except subprocess.TimeoutExpired:
        return False
    except OSError as exc:
        raise IsolationUnavailable("Could not start the calibration sandbox") from exc
    return done.returncode == 0


def require_isolation():
    """Verify that Python starts and that the installed sandbox enforces the restrictions."""
    with tempfile.TemporaryDirectory(prefix="leo-calibration-probe-") as folder:
        outside = Path(folder)
        (outside / "private").touch()
        workdir = outside / "work"
        workdir.mkdir()
        (workdir / "probe.py").write_text("""
import mmap
import os
from pathlib import Path
import socket

assert not os.environ

def bind():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))

for action in (
    lambda: (Path.cwd().parent / "private").read_bytes(),
    lambda: Path("write").touch(),
    bind,
    os.fork,
):
    try:
        action()
    except PermissionError:
        continue
    raise AssertionError("operation escaped the calibration sandbox")
try:
    mmap.mmap(-1, 192 * 1024**2)
except OSError:
    pass
else:
    raise AssertionError("memory limit did not apply")
""")
        if not run_isolated(workdir, "probe.py"):
            raise IsolationUnavailable("Calibration sandbox is unavailable or failed its isolation checks")
