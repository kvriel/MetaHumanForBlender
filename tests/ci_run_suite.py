"""Run one test suite and decide whether it passed, for the Checks workflow (.github/workflows/checks.yml).

    python tests/ci_run_suite.py -- <command> [<argument> ...]

The suites print [PASS] / [FAIL] lines, and some exit 0 after a [FAIL] (bind_core_test, blender_groom_test),
so the exit code alone doesn't tell. A suite passes when it exits 0, prints at least one [PASS], and prints
no [FAIL] and no Traceback, on stdout or stderr. Its output is passed through as it runs; the verdict comes
last. Exits 0 if the suite passed, else 1.
"""

import subprocess
import sys


def verdict(code: int, output: bytes) -> str:
    """Why a run failed, or "" if it passed."""
    why = []
    if code:
        why.append(f"exit code {code}")
    if b"[PASS]" not in output:
        why.append("no [PASS] line")
    if b"[FAIL]" in output:
        why.append(f"{output.count(b'[FAIL]')} [FAIL] line(s)")
    if b"Traceback" in output:
        why.append("a Traceback")
    return ", ".join(why)


def main() -> int:
    if "--" not in sys.argv or sys.argv.index("--") == len(sys.argv) - 1:
        print(__doc__)
        return 2
    cmd = sys.argv[sys.argv.index("--") + 1:]
    out = sys.stdout.buffer
    seen = bytearray()
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
        for line in proc.stdout:
            seen += line
            out.write(line)
            out.flush()
    why = verdict(proc.returncode, bytes(seen))
    passes = seen.count(b"[PASS]")
    print(f"\n== {'FAILED' if why else 'passed'}: {' '.join(cmd)}" + (f" ({why})" if why else f" ({passes} passed)"))
    return 1 if why else 0


if __name__ == "__main__":
    sys.exit(main())
