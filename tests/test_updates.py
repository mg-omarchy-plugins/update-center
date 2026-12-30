"""python3 tests/test_updates.py"""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), ".."))
import updates


class Reading(unittest.TestCase):
    def test_headings_and_lines(self):
        reader = updates.Reader()
        lines = reader.feed("\x1b[32m\nUpdate system packages\x1b[0m\r\n:: Synchronizing...\r\n")
        self.assertEqual(lines, ["Update system packages", ":: Synchronizing..."])
        self.assertEqual((reader.step, reader.detail), ("Update system packages", ":: Synchronizing..."))
        reader.feed("\x1b[32mUpdate mise\x1b[0m\n")
        self.assertEqual((reader.step, reader.detail), ("Update mise", ""))

    def test_split_anywhere(self):
        text = "\x1b[32m\nStep one\x1b[0m\r\n(2/4) upgrading mise-bin   [######--]  50%\r(2/4) upgrading mise-bin   [########] 100%\r\n"
        whole, pieces = updates.Reader(), updates.Reader()
        whole.feed(text)
        for character in text:
            pieces.feed(character)
        self.assertEqual((pieces.step, pieces.detail, pieces.progress), (whole.step, whole.detail, whole.progress))
        self.assertEqual((whole.step, whole.progress), ("Step one", 0.25))
        self.assertEqual(whole.detail, "upgrading mise-bin 100%")

    def test_only_changes_count(self):
        reader = updates.Reader()
        reader.feed("(3/3) checking keys in keyring\n")
        self.assertIsNone(reader.progress)

    def test_marks_are_dropped(self):
        self.assertEqual(updates.plain("\x1b]3008;start=1;user=u\x1b\\\x1b[1mok\x1b[0m\x07"), "ok")


class Restart(unittest.TestCase):
    def test_only_since_the_start(self):
        now = time.time()
        stamp = lambda at: time.strftime("%Y-%m-%dT%H:%M:%S+0300", time.localtime(at))
        log = [
            "[%s] [ALPM] upgraded systemd (1 -> 2)\n" % stamp(now - 100),
            "[%s] [ALPM] upgraded nvidia-utils (1 -> 2)\n" % stamp(now + 100),
            "[%s] [ALPM] running 'x.hook'...\n" % stamp(now + 100),
            "broken\n",
        ]
        self.assertEqual(updates.upgraded_since(log, now), {"nvidia-utils"})

    def test_names(self):
        reasons = lambda name: [r for r, p in updates.NEEDS_RESTART if p.match(name)]
        self.assertEqual(reasons("nvidia-utils"), ["graphics"])
        self.assertEqual(reasons("linux-omarchy-nvidia-open"), ["graphics"])
        self.assertEqual(reasons("nvidia-container-toolkit"), [])
        self.assertEqual(reasons("systemd-libs"), [])


class Running(unittest.TestCase):
    def test_as_in_a_terminal(self):
        log = io.StringIO()
        code = updates.run_logged(["bash", "-c", "[ -t 0 ] && echo terminal; exit 3"], dict(os.environ), log, lambda reader: None)
        self.assertEqual((code, log.getvalue()), (3, "terminal\n"))

    def test_a_helper_left_behind(self):
        started = time.monotonic()
        code = updates.run_logged(["bash", "-c", "trap '' HUP; sleep 20 & echo done"], dict(os.environ), io.StringIO(), lambda reader: None)
        self.assertEqual(code, 0)
        self.assertLess(time.monotonic() - started, 6)


class Asking(unittest.TestCase):
    def test_says_so_while_the_dialog_is_up(self):
        with tempfile.TemporaryDirectory() as folder:
            mark, seen = os.path.join(folder, "asking"), os.path.join(folder, "seen")
            with open(os.path.join(folder, "pinentry"), "w") as file:
                file.write("#!/bin/sh\ncat >/dev/null\ncp '%s' '%s'\necho 'D pass%%25word'\n" % (mark, seen))
            os.chmod(file.name, 0o755)
            environment = dict(os.environ, PATH=folder + ":" + os.environ["PATH"], MG_UPDATE_ASKING=mark)
            askpass = os.path.join(updates.HERE, "askpass", "askpass")
            self.assertEqual(subprocess.check_output([askpass], env=environment), b"pass%word\n")
            with open(seen) as file:
                self.assertEqual(file.read(), "1")
            self.assertEqual(os.path.getsize(mark), 0)


class NoticeOnly(unittest.TestCase):
    """Firmware is listed, but nothing here installs it."""

    def update(self, names, sources):
        ran = []

        def run(command, environment, log, on_change):
            ran.append(os.path.basename(command[1]))
            return 0

        with tempfile.TemporaryDirectory() as folder, contextlib.ExitStack() as patches:
            for name, value in {
                "STATE": folder + "/state.json", "LOG": folder + "/update.log", "CANCELLED": folder + "/cancelled",
                "ASKING": folder + "/asking",
                "run_logged": run, "check": lambda *a, **k: [], "notify": lambda *a: None, "restart_reasons": lambda: [],
            }.items():
                patches.enter_context(mock.patch.object(updates, name, value))
            state = updates.State()
            for name in sources:
                state.source(name)["items"] = [{"name": "x", "from": "1", "to": "2"}]
            state.save()
            updates.update(names, mock.Mock())
            return ran, updates.read_json(updates.STATE)

    def test_not_with_everything(self):
        ran, state = self.update([], ["uv", "firmware"])
        self.assertEqual(ran, ["uv.sh"])
        firmware = [s for s in state["sources"] if s["id"] == "firmware"][0]
        self.assertEqual((firmware["status"], len(firmware["items"])), ("", 1))

    def test_not_when_named(self):
        self.assertEqual(self.update(["firmware"], ["uv", "firmware"])[0], [])

    def test_the_window_is_told(self):
        state = self.update([], ["uv", "firmware"])[1]
        self.assertEqual({s["id"]: s.get("notice", False) for s in state["sources"]}, {"uv": False, "firmware": True})


class Firmware(unittest.TestCase):
    """sources/firmware.sh, with a stand-in for fwupdmgr."""

    LISTED = '{"Devices": [{"Name": "SSD", "Flags": ["updatable", "supported"]}, {"Name": "Camera", "Flags": ["updatable"]}]}'
    UNLISTED = '{"Devices": [{"Name": "Camera", "Flags": ["updatable"]}]}'
    UPDATES = (
        '{"Devices": [{"Name": "System\\tFirmware", "Version": "1.0", "Releases": [{"Version": "1.2"}, {"Version": "1.1"}]},'
        ' {"Name": "Nothing newer", "Version": "3", "Releases": []}, {"Name": "No list", "Version": "3"}]}'
    )

    def run_source(self, verb, refresh=0, devices=LISTED, found=UPDATES, code=0):
        with tempfile.TemporaryDirectory() as folder:
            with open(folder + "/fwupdmgr", "w") as file:
                file.write(
                    "#!/bin/bash\necho \"$*\" >>'%s/calls'\ncase $1 in\nrefresh) exit %d ;;\n"
                    "get-devices) echo '%s'; exit %d ;;\nget-updates) echo '%s'; exit %d ;;\n*) exit 9 ;;\nesac\n"
                    % (folder, refresh, devices, code, found, code)
                )
            os.chmod(folder + "/fwupdmgr", 0o755)
            path = os.path.join(updates.HERE, "sources", "firmware.sh")
            done = subprocess.run(["bash", path, verb], env=dict(os.environ, PATH=folder + ":" + os.environ["PATH"]), stdout=subprocess.PIPE, text=True)
            calls = open(folder + "/calls").read().splitlines() if os.path.exists(folder + "/calls") else []
            return done.returncode, done.stdout, calls

    def test_lists_the_newest(self):
        self.assertEqual(self.run_source("list")[:2], (0, "System Firmware\t1.0\t1.2\n"))

    def test_none(self):
        self.assertEqual(self.run_source("list", found='{"Devices": []}')[:2], (0, ""))

    def test_a_recent_catalogue_is_fine(self):
        self.assertEqual(self.run_source("list", refresh=2)[0], 0)

    def test_trouble_is_not_up_to_date(self):
        self.assertNotEqual(self.run_source("list", refresh=1)[0], 0)
        self.assertNotEqual(self.run_source("list", code=1)[0], 0)
        self.assertNotEqual(self.run_source("list", found='{"Error": {"Message": "no"}}')[0], 0)

    def test_only_where_the_catalogue_has_a_device(self):
        self.assertEqual(self.run_source("available")[0], 0)
        self.assertNotEqual(self.run_source("available", devices=self.UNLISTED)[0], 0)
        # Not known: stays, for list to say that it could not check.
        self.assertEqual(self.run_source("available", refresh=1, devices=self.UNLISTED)[0], 0)
        self.assertEqual(self.run_source("available", code=1)[0], 0)

    def test_not_without_fwupd(self):
        with tempfile.TemporaryDirectory() as folder:
            for program in ("bash", "jq"):
                os.symlink(shutil.which(program), folder + "/" + program)
            path = os.path.join(updates.HERE, "sources", "firmware.sh")
            self.assertEqual(subprocess.run([folder + "/bash", path, "available"], env={"PATH": folder}).returncode, 1)

    def test_never_installs_or_reports(self):
        for verb in ("available", "list", "update"):
            code, _, calls = self.run_source(verb)
            for call in calls:
                self.assertIn(call.split()[0], ("refresh", "get-devices", "get-updates"))
                self.assertIn("--json", call.split())
        self.assertNotEqual(code, 0)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
