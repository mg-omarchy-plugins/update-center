"""python3 tests/test_updates.py"""
import io
import os
import sys
import time
import unittest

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


if __name__ == "__main__":
    unittest.main()
