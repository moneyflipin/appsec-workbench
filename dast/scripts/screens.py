"""Display recorded terminal output on an Xvfb screen and capture it with scrot."""

import ctypes as C
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import tempfile
import time
import textwrap


def transcript(run, stage):
    if stage == "build":
        output = (run / "logs/build.txt").read_bytes()
        lines = output.splitlines()
        if len(lines) <= 28:
            return output
        command, _, _ = output.partition(b"\n\n")
        return b"\n".join([*command.splitlines()[:8], b"", b"...", *lines[-24:], b""])
    recording = (run / "logs/fuzzing.txt").read_bytes()
    for frame in reversed(recording.split(b"\x1b[H")):
        if b"process timing" in frame and b"overall results" in frame:
            return b"\x1b[H" + frame.split(b"\x1b[?25h", 1)[0]
    raise RuntimeError("AFL terminal frame missing from logs/fuzzing.txt")


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def wait_for_terminal(terminal, marker):
    deadline = time.monotonic() + 10
    while not marker.exists():
        if terminal.poll() is not None:
            raise RuntimeError(f"xterm exited with status {terminal.returncode} before displaying the transcript")
        if time.monotonic() >= deadline:
            raise RuntimeError("xterm did not display the transcript within 10 seconds")
        time.sleep(0.05)
    time.sleep(0.25)


def replay_without_pty(data, env):
    """Show the transcript in the Xvfb root window when no PTY can be opened."""
    xlib = C.CDLL("libX11.so.6")
    display_type = C.c_void_p
    resource = C.c_ulong
    integer = C.c_int
    string = C.c_char_p
    gc_type = C.c_void_p
    signatures = {
        "XOpenDisplay": (display_type, [string]),
        "XCloseDisplay": (integer, [display_type]),
        "XDefaultRootWindow": (resource, [display_type]),
        "XSetWindowBackground": (integer, [display_type, resource, resource]),
        "XClearWindow": (integer, [display_type, resource]),
        "XCreateGC": (gc_type, [display_type, resource, resource, C.c_void_p]),
        "XLoadFont": (resource, [display_type, string]),
        "XSetFont": (integer, [display_type, gc_type, resource]),
        "XSetForeground": (integer, [display_type, gc_type, resource]),
        "XDrawString": (integer, [display_type, resource, gc_type, integer, integer, string, integer]),
        "XSync": (integer, [display_type, integer]),
    }
    for name, (result, args) in signatures.items():
        function = getattr(xlib, name)
        function.restype = result
        function.argtypes = args

    display = xlib.XOpenDisplay(env["DISPLAY"].encode("ascii"))
    if not display:
        raise RuntimeError("could not connect to Xvfb for transcript replay")
    window = xlib.XDefaultRootWindow(display)
    xlib.XSetWindowBackground(display, window, 0x14191E)
    xlib.XClearWindow(display, window)
    gc = xlib.XCreateGC(display, window, 0, None)
    xlib.XSetFont(display, gc, xlib.XLoadFont(display, b"10x20"))
    xlib.XSetForeground(display, gc, 0xE1E9EE)

    # Convert the terminal control sequences into the visible characters.
    parts = re.split(r"(\x1b\([0B])", data.decode("utf-8", errors="replace"))
    drawing_mode = False
    box_characters = str.maketrans("lkmjwvutnqx", "+++++++++-|")
    visible = []
    for part in parts:
        if part in ("\x1b(0", "\x1b(B"):
            drawing_mode = part.endswith("0")
            continue
        plain = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", part)
        visible.append(plain.translate(box_characters) if drawing_mode else plain)
    text = "".join(visible).translate(str.maketrans({
        "─": "-", "━": "-", "═": "-", "│": "|", "┃": "|", "║": "|",
        **dict.fromkeys("┌┐└┘├┤┬┴┼╔╗╚╝╠╣╦╩╬", "+"),
    }))
    lines = []
    for line in text.splitlines():
        lines.extend(textwrap.wrap(line, width=152, replace_whitespace=False) or [""])
    for row, line in enumerate(lines[-46:]):
        value = line.encode("latin-1", errors="replace")
        xlib.XDrawString(display, window, gc, 24, 35 + 20 * row, value, len(value))
    xlib.XSync(display, False)
    return xlib, display


def capture(data, output):
    with tempfile.TemporaryDirectory(prefix="dast-screen-") as directory:
        root = Path(directory)
        content = root / "transcript"
        content.write_bytes(data)
        marker = root / "ready"
        with (root / "capture.log").open("w+b") as diagnostics:
            reader, writer = os.pipe()
            try:
                server = subprocess.Popen(
                    ["Xvfb", "-displayfd", str(writer), "-screen", "0", "1600x1000x24",
                     "-dpi", "96", "-nolisten", "tcp", "-noreset"],
                    pass_fds=(writer,), stdout=diagnostics, stderr=diagnostics,
                )
            except BaseException:
                os.close(reader)
                raise
            finally:
                os.close(writer)
            terminal = None
            replay = None
            try:
                if not select.select([reader], [], [], 10)[0]:
                    raise RuntimeError("Xvfb did not start within 10 seconds")
                display = os.read(reader, 32).decode("ascii").strip()
                if not display.isdecimal():
                    raise RuntimeError("Xvfb did not return a display number")
                env = dict(os.environ, DISPLAY=":" + display)
                terminal = subprocess.Popen(
                    ["xterm", "-ut", "-geometry", "98x34+0+0", "-fa", "DejaVu Sans Mono", "-fs", "18",
                     "-bg", "#14191e", "-fg", "#e1e9ee", "-b", "12",
                     "-e", "/bin/sh", "-c", 'cat "$1" && : > "$2"; exec sleep 30',
                     "sh", str(content), str(marker)],
                    env=env, stdout=diagnostics, stderr=diagnostics,
                )
                try:
                    wait_for_terminal(terminal, marker)
                except RuntimeError as error:
                    print(f"xterm replay unavailable: {error}; using X11 transcript window",
                          file=sys.stderr)
                    stop(terminal)
                    replay = replay_without_pty(data, env)
                subprocess.run(["scrot", str(output)], env=env, check=True, timeout=10,
                               stdout=diagnostics, stderr=diagnostics)
            except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                diagnostics.seek(0)
                detail = diagnostics.read().decode("utf-8", errors="replace").strip()
                raise RuntimeError(f"{error}\n{detail}".strip()) from error
            finally:
                os.close(reader)
                if terminal is not None:
                    stop(terminal)
                if replay is not None:
                    xlib, display = replay
                    xlib.XCloseDisplay(display)
                stop(server)


def main():
    run = Path(sys.argv[1]).resolve()
    stage = sys.argv[2]
    output = run / "screenshots"
    output.mkdir(exist_ok=True)
    capture(transcript(run, stage), output / (stage + ".png"))


if __name__ == "__main__":
    sys.tracebacklimit = 0
    main()
