#!/usr/bin/env python3
"""Checks for updates and installs them, for the window and without it.

  updates.py refresh            look again at what is known: is anything
                                running, is a restart needed
  updates.py startup            check, once per boot, if that is on
  updates.py check              check everything now
  updates.py update [id...]     install, in the background
  updates.py set startup on|off

What there is to update is in sources/, one file each. What is known is in one
JSON file, which the window watches. It outlives the shell, which an update
restarts.
"""
import argparse
import codecs
import concurrent.futures
import contextlib
import errno
import fcntl
import json
import os
import pty
import re
import select
import signal
import struct
import subprocess
import sys
import termios
import time

HERE = os.path.dirname(os.path.realpath(__file__))
HOME = os.path.expanduser("~")
STATE_DIR = os.path.join(os.environ.get("XDG_STATE_HOME") or HOME + "/.local/state", "mg-update-center")
CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or HOME + "/.config", "omarchy")
RUN_DIR = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or STATE_DIR, "mg-update-center")
STATE = os.path.join(STATE_DIR, "state.json")
LOG = os.path.join(STATE_DIR, "update.log")
ASKING = os.path.join(STATE_DIR, "asking")
CONFIG = os.path.join(CONFIG_DIR, "update-center.json")
LOCK = os.path.join(RUN_DIR, "lock")
CANCELLED = os.path.join(RUN_DIR, "cancelled")
PACMAN_LOG = "/var/log/pacman.log"

# In the order they are updated and shown. Omarchy's update does the second
# line's as well.
ORDER = ["system", "aur", "mise", "flatpak", "plugins", "themes", "neovim", "npm", "uv", "firmware"]
WITH_SYSTEM = ["aur", "mise"]
# Listed, but never installed from here.
NOTICE = ["firmware"]
LIST_TIMEOUT = 300


# ---- reading what programs print

ESCAPES = re.compile(
    r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"  # titles and marks
    r"|\x1b\[[0-?]*[ -/]*[@-~]"  # colors and cursor moves
    r"|\x1b[()][A-Z0-9]|\x1b[@-Z\\^_=>78]"
)
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
BAR = re.compile(r"\s*\[[#\-=>cCo. ]{5,}\]")
COUNTED = re.compile(r"^\(\s*(\d+)/(\d+)\)\s*(.*)$")
CHANGES = re.compile(r"^(upgrading|installing|reinstalling|downgrading|removing)\b")
GREEN = re.compile(r"^(?:\s|\x1b\[0?m)*\x1b\[(?:0;)?32m")


def plain(text):
    return CONTROL.sub("", ESCAPES.sub("", text)).strip()


class Reader:
    """Follows output as it comes: the last heading, the last line, how far."""

    def __init__(self):
        self.pending = ""
        self.green = False
        self.step = ""
        self.detail = ""
        self.progress = None

    def feed(self, text):
        """Takes output and gives the finished lines in it, without colors."""
        # A line that is drawn over again ends in \r and counts as one, but is
        # not worth keeping.
        parts = re.split(r"(\r\n|\n|\r)", self.pending + text)
        self.pending = parts.pop()
        lines = []
        for raw, end in zip(parts[::2], parts[1::2]):
            line = self.line(raw)
            if end != "\r" and line:
                lines.append(line)
        if self.pending and "\x1b" not in self.pending[-20:]:
            self.show(plain(self.pending))
        return lines

    def line(self, raw):
        # Omarchy's headings are green, some with the color on the line before.
        heading = self.green or bool(GREEN.match(raw))
        line = plain(raw)
        if not line:
            self.green = heading and "\x1b[0m" not in raw
            return ""
        self.green = False
        if heading:
            self.step, self.detail, self.progress = line, "", None
        else:
            self.show(line)
        return line

    def show(self, line):
        line = BAR.sub("", line).strip()
        if not line:
            return
        counted = COUNTED.match(line)
        if counted and CHANGES.match(counted.group(3)):
            self.progress = max(0, int(counted.group(1)) - 1) / max(1, int(counted.group(2)))
            line = counted.group(3)
        elif counted or line.startswith("::"):
            self.progress = None
        self.detail = re.sub(r"\s{2,}", "  ", line)[:200]


# ---- does the machine need a restart

NEEDS_RESTART = [
    ("graphics", re.compile(r"^(nvidia-utils|nvidia(-(open|dkms|lts|open-dkms|open-lts))?|linux-.*-nvidia.*)$")),
    ("system", re.compile(r"^(systemd|glibc|dbus-broker|dbus)$")),
    ("microcode", re.compile(r"^(amd|intel)-ucode$")),
]
UPGRADED = re.compile(r"^\[([^\]]+)\] \[ALPM\] (?:upgraded|downgraded) (\S+) \(")


def upgraded_since(lines, since):
    names = set()
    for line in lines:
        match = UPGRADED.match(line)
        if not match:
            continue
        try:
            at = time.mktime(time.strptime(match.group(1)[:19], "%Y-%m-%dT%H:%M:%S"))
        except ValueError:
            continue
        if at >= since:
            names.add(match.group(2))
    return names


def restart_reasons():
    reasons = []
    modules = "/usr/lib/modules/%s/modules.builtin" % os.uname().release
    owned = os.path.exists(modules) and (
        subprocess.run(["pacman", "-Qo", "--", modules], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    )
    if not owned:
        reasons.append("kernel")
    try:
        with open("/proc/uptime") as file:
            started = time.time() - float(file.read().split()[0])
        with open(PACMAN_LOG, errors="replace") as file:
            names = upgraded_since(file, started)
        reasons += [reason for reason, pattern in NEEDS_RESTART if any(pattern.match(name) for name in names)]
    except (OSError, ValueError):
        pass
    for pid in subprocess.run(["pgrep", "-x", "Hyprland"], stdout=subprocess.PIPE, text=True).stdout.split():
        try:
            if os.readlink("/proc/%s/exe" % pid).endswith(" (deleted)"):
                reasons.append("hyprland")
                break
        except OSError:
            pass
    if not reasons and os.path.exists(HOME + "/.local/state/omarchy/reboot-required"):
        reasons.append("other")
    return reasons


# ---- state and settings


def read_json(path):
    try:
        with open(path) as file:
            data = json.load(file)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = "%s.%d" % (path, os.getpid())
    with open(temporary, "w") as file:
        json.dump(data, file)
        file.write("\n")
    os.replace(temporary, path)


def checks_at_startup():
    return read_json(CONFIG).get("startup") is not False


class State:
    def __init__(self):
        known = read_json(STATE)
        self.data = {
            "checked": known.get("checked") or 0,
            "activity": "",
            "sources": [s for s in known.get("sources") or [] if isinstance(s, dict) and s.get("id") in ORDER],
            "step": "",
            "detail": "",
            "progress": None,
            "result": known.get("result") or "",
            "restart": [],
        }
        self.written = 0

    def save(self, gently=False):
        if gently and time.monotonic() - self.written < 0.2:
            return
        self.written = time.monotonic()
        write_json(STATE, self.data)

    def source(self, name):
        for source in self.data["sources"]:
            if source["id"] == name:
                return source
        source = {"id": name, "status": "", "items": [], "notice": name in NOTICE}
        self.data["sources"].append(source)
        self.data["sources"].sort(key=lambda s: ORDER.index(s["id"]))
        return source

    def drop(self, name):
        self.data["sources"] = [s for s in self.data["sources"] if s["id"] != name]

    def settle(self):
        """Nothing is running, whatever the file says: it was interrupted."""
        for source in self.data["sources"]:
            if source.get("status") in ("updating", "waiting"):
                source["status"] = "failed"
                self.data["result"] = "failed"
            elif source.get("status") == "checking":
                source["status"] = ""
        self.data["restart"] = restart_reasons()


@contextlib.contextmanager
def only_one(patience=0):
    """Gives whether this is the only one at work, which it then stays."""
    os.makedirs(RUN_DIR, mode=0o700, exist_ok=True)
    descriptor = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    until = time.monotonic() + patience
    try:
        while True:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= until:
                    yield False
                    return
            time.sleep(0.1)
        yield True
    finally:
        os.close(descriptor)


# ---- checking


def script(name):
    return ["bash", os.path.join(HERE, "sources", name + ".sh")]


def look(name):
    """What a source has: None when it is not on this machine, "failed", or a list."""
    try:
        quiet = {"stdin": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "start_new_session": True}
        if subprocess.run(script(name) + ["available"], stdout=subprocess.DEVNULL, timeout=60, **quiet).returncode:
            return None
        found = subprocess.run(script(name) + ["list"], stdout=subprocess.PIPE, text=True, errors="replace", timeout=LIST_TIMEOUT, **quiet)
    except (OSError, subprocess.TimeoutExpired):
        return "failed"
    if found.returncode:
        return "failed"
    items = []
    for line in found.stdout.splitlines()[:2000]:
        name, old, new = (plain(part)[:120] for part in (line.split("\t") + ["", ""])[:3])
        if name:
            items.append({"name": name, "from": old, "to": new})
    return items


def check(state, names, after_update=False):
    state.data["activity"] = "checking"
    for source in state.data["sources"]:
        if source["id"] in names and not after_update:
            source["status"] = "checking"
    state.save()
    failed = []
    with concurrent.futures.ThreadPoolExecutor(len(ORDER)) as pool:
        jobs = {pool.submit(look, name): name for name in names}
        for job in concurrent.futures.as_completed(jobs):
            name, found = jobs[job], job.result()
            if found is None:
                state.drop(name)
            elif found == "failed":
                failed.append(name)
                if not after_update:
                    state.source(name)["status"] = "unknown"
            else:
                source = state.source(name)
                source["items"] = found
                if not after_update or source.get("status") not in ("done", "failed", "cancelled"):
                    source["status"] = ""
            state.save()
    if not failed or len(failed) < len(names):
        state.data["checked"] = int(time.time())
    return failed


def command_check(startup=False):
    # Another bar may still be taking a quick look when this one starts.
    with only_one(patience=5) as alone:
        if alone:
            check_everything(startup)


def check_everything(startup):
    state = State()
    state.settle()
    state.data["result"] = ""
    failed = check(state, ORDER)
    # At startup the network may still be on its way.
    for _ in range(4 if startup and failed else 0):
        time.sleep(15)
        failed = check(state, failed)
        if not failed:
            break
    state.data["activity"] = ""
    state.data["restart"] = restart_reasons()
    state.save()


def boot_id():
    with open("/proc/sys/kernel/random/boot_id") as file:
        return file.read().strip()


def command_startup():
    marker = os.path.join(RUN_DIR, "started")
    os.makedirs(RUN_DIR, mode=0o700, exist_ok=True)
    try:
        # One per boot, though every bar on every monitor asks.
        with open(marker, "x") as file:
            file.write(boot_id())
    except FileExistsError:
        return command_refresh()
    command_refresh()
    if checks_at_startup():
        command_check(startup=True)


def command_refresh():
    with only_one() as alone:
        if alone:
            refresh()


def refresh():
    state = State()
    state.settle()
    state.save()
    # Updated some other way since: what is listed may be done already.
    try:
        changed = state.data["checked"] and os.path.getmtime(PACMAN_LOG) > state.data["checked"]
    except OSError:
        changed = False
    if changed and any(s["id"] == "system" and s["items"] for s in state.data["sources"]):
        check(state, ["system"])
        state.data["activity"] = ""
        state.save()


# ---- updating


def run_logged(command, environment, log, on_change):
    """Runs a command as if in a terminal, and returns how it ended."""
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 160, 0, 0))

    def own_terminal():
        os.setsid()
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)

    process = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave, env=environment, cwd=HOME, preexec_fn=own_terminal)
    os.close(slave)
    reader = Reader()
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    quiet_since = time.monotonic()
    ended = None
    while True:
        ready, _, _ = select.select([master], [], [], 0.5)
        if ready:
            try:
                data = os.read(master, 65536)
            except OSError as error:
                if error.errno != errno.EIO:
                    raise
                data = b""
            if not data:
                break
            quiet_since = time.monotonic()
            for line in reader.feed(decoder.decode(data)):
                log.write(line + "\n")
            log.flush()
            on_change(reader)
        elif process.poll() is not None:
            # A helper left running can hold the terminal open after the end.
            ended = ended or time.monotonic()
            if time.monotonic() - ended > 2:
                break
        elif time.monotonic() - quiet_since > 10 and plain(reader.pending).startswith("[sudo]"):
            # Asked for the password where nobody can give it.
            log.write(plain(reader.pending) + "\n")
            os.killpg(process.pid, signal.SIGTERM)
            quiet_since = time.monotonic()
    os.close(master)
    if plain(reader.pending):
        log.write(plain(reader.pending) + "\n")
    return process.wait()


def update_environment():
    environment = dict(os.environ)
    environment["PATH"] = os.path.join(HERE, "askpass") + ":" + environment.get("PATH", "/usr/bin")
    environment["SUDO_ASKPASS"] = os.path.join(HERE, "askpass", "askpass")
    environment["MG_UPDATE_CANCELLED"] = CANCELLED
    environment["MG_UPDATE_ASKING"] = ASKING
    environment["TERM"] = "xterm-256color"
    environment.pop("OMARCHY_UPDATE_LOGGED", None)
    return environment


def notify(title, body):
    if title:
        subprocess.run(["notify-send", "--app-name=Update center", "--icon=system-software-update", title, body], stderr=subprocess.DEVNULL)


def command_run(names, texts):
    with only_one(patience=5) as alone:
        if not alone:
            return 1
        update(names, texts)
    return 0


def update(names, texts):
    state = State()
    state.settle()
    known = [s["id"] for s in state.data["sources"] if s["id"] not in NOTICE]
    names = [name for name in ORDER if name in known and (name in names or not names and state.source(name)["items"])]
    if "system" in names:
        names = [name for name in names if name not in WITH_SYSTEM]
    if not names:
        state.save()
        return

    state.data.update(activity="updating", result="", step="", detail="", progress=None)
    for source in state.data["sources"]:
        source["status"] = "waiting" if source["id"] in names else ""
    state.save()
    if os.path.exists(CANCELLED):
        os.unlink(CANCELLED)

    def changed(reader):
        state.data.update(step=reader.step, detail=reader.detail, progress=reader.progress)
        state.save(gently=True)

    touched = set()
    with open(LOG, "w") as log:
        for name in names:
            source = state.source(name)
            source["status"] = "updating"
            state.data.update(step="", detail="", progress=None)
            state.save()
            # Left behind if the last one was cut off while asking.
            open(ASKING, "w").close()
            log.write("==== %s  %s\n" % (name, time.strftime("%Y-%m-%d %H:%M:%S")))
            code = run_logged(script(name) + ["update"], update_environment(), log, changed)
            log.write("==== %s ended with %d\n\n" % (name, code))
            log.flush()
            touched.update([name] + (WITH_SYSTEM if name == "system" else []))
            if code and os.path.exists(CANCELLED):
                source["status"] = "cancelled"
                state.data["result"] = "cancelled"
                break
            source["status"] = "failed" if code else "done"
            if code:
                state.data["result"] = "failed"
    for source in state.data["sources"]:
        if source["status"] == "waiting":
            source["status"] = ""
    state.data.update(step="", detail="", progress=None)
    if state.data["result"] != "cancelled":
        state.data["result"] = state.data["result"] or "done"
        # Look again at what is left, rather than assume.
        check(state, [name for name in ORDER if name in touched], after_update=True)
    state.data["activity"] = ""
    state.data["restart"] = restart_reasons()
    state.save()

    if state.data["result"] == "failed":
        notify(texts.failed, texts.failed_body)
    elif state.data["result"] == "done":
        notify(texts.done, texts.restart_body if state.data["restart"] else "")


def command_update(arguments):
    """Starts the update as a service of its own, since it restarts the shell."""
    passed = ["PATH", "WAYLAND_DISPLAY", "DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE", "OMARCHY_PATH", "LANG", "SHELL"]
    environment = ["--setenv=%s=%s" % (key, os.environ[key]) for key in passed if key in os.environ]
    environment += ["--setenv=MG_UPDATE_TITLE=" + arguments.title, "--setenv=MG_UPDATE_TEXT=" + arguments.text]
    # What an update starts again, such as a browser, goes on after it.
    unit = ["systemd-run", "--user", "--collect", "--quiet", "--unit=mg-update-center", "--property=KillMode=process"]
    texts = ["--%s=%s" % (key.replace("_", "-"), getattr(arguments, key)) for key in ("done", "failed", "failed_body", "restart_body")]
    return subprocess.run(unit + environment + [sys.executable, os.path.realpath(__file__), "run"] + texts + arguments.names).returncode


def main():
    parser = argparse.ArgumentParser(prog="updates.py", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("refresh", "startup", "check"):
        commands.add_parser(name)
    for name in ("update", "run"):
        command = commands.add_parser(name)
        command.add_argument("names", nargs="*", metavar="id")
        for text in ("--title", "--text", "--done", "--failed", "--failed-body", "--restart-body"):
            command.add_argument(text, default="")
    change = commands.add_parser("set")
    change.add_argument("key", choices=["startup"])
    change.add_argument("value", choices=["on", "off"])
    arguments = parser.parse_args()

    if arguments.command == "check":
        return command_check()
    if arguments.command == "startup":
        return command_startup()
    if arguments.command == "refresh":
        return command_refresh()
    if arguments.command == "update":
        return command_update(arguments)
    if arguments.command == "run":
        return command_run(arguments.names, arguments)
    write_json(CONFIG, dict(read_json(CONFIG), startup=arguments.value == "on"))
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
