#!/usr/bin/env python3
"""Run one clean interactive CLI prompt; exit on its final response, not a timer."""

import argparse
import ctypes
import errno
import json
import os
from pathlib import Path
import pty
import selectors
import signal
import sys
import uuid


class Completion:
    def __init__(self):
        self.turn = None
        self.tools = False
        self.final = False
        self.failed = False

    def feed(self, event):
        kind, data = event["type"], event.get("data", {})
        if kind == "assistant.turn_start":
            self.turn = data["turnId"]
            self.tools = self.final = False
        elif kind == "assistant.message" and data.get("turnId") == self.turn:
            self.tools |= bool(data.get("toolRequests"))
            self.final |= bool(data.get("content")) and data.get("phase") in (None, "final")
        elif kind == "session.error":
            self.failed = True
            return True
        return (
            kind == "assistant.turn_end"
            and data.get("turnId") == self.turn
            and self.final
            and not self.tools
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", required=True)
    parser.add_argument("--session-id", required=True)
    args, rest = parser.parse_known_args()
    sid = str(uuid.UUID(args.session_id))
    directory = Path.home() / ".copilot/session-state" / sid
    directory.mkdir(parents=True, exist_ok=True)
    events = directory / "events.jsonl"
    if events.exists():
        raise SystemExit("interactive control requires a new session, not a resume")

    libc = ctypes.CDLL(None, use_errno=True)
    notify = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
    if notify < 0:
        raise OSError(ctypes.get_errno(), "inotify_init1")
    # Register before launching so a fast session cannot finish before the watch.
    if libc.inotify_add_watch(notify, os.fsencode(directory), 0x2 | 0x8 | 0x100) < 0:
        raise OSError(ctypes.get_errno(), "inotify_add_watch")
    pid, terminal = pty.fork()
    if pid == 0:
        os.execvp("copilot", ["copilot", "-i", args.p, "--session-id", sid, *rest])

    def forward(signum, _frame):
        try:
            os.kill(pid, signum)
        except ProcessLookupError:
            pass

    signal.signal(signal.SIGTERM, forward)
    signal.signal(signal.SIGINT, forward)
    state = Completion()
    offset = 0
    pending = b""
    closing = False
    status = None
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(terminal, selectors.EVENT_READ)
            selector.register(notify, selectors.EVENT_READ)
            while status is None:
                for key, _ in selector.select():
                    if key.fd == terminal:
                        try:
                            output = os.read(terminal, 65536)
                        except OSError as exc:
                            if exc.errno != errno.EIO:
                                raise
                            output = b""
                        if not output:
                            _, status = os.waitpid(pid, 0)
                            break
                        sys.stdout.buffer.write(output)
                        sys.stdout.buffer.flush()
                        if b"\x1b[6n" in output:
                            os.write(terminal, b"\x1b[1;1R")
                    else:
                        os.read(notify, 65536)
                        if not events.exists():
                            continue
                        with events.open("rb") as stream:
                            stream.seek(offset)
                            pending += stream.read()
                            offset = stream.tell()
                        lines = pending.split(b"\n")
                        pending = lines.pop()
                        for line in lines:
                            if line and state.feed(json.loads(line)) and not closing:
                                closing = True
                                os.write(terminal, b"\x04")
        return os.waitstatus_to_exitcode(status) or int(state.failed or not closing)
    finally:
        os.close(terminal)
        os.close(notify)
        if status is None:
            forward(signal.SIGTERM, None)
            os.waitpid(pid, 0)


if __name__ == "__main__":
    sys.exit(main())
