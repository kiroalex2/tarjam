import os
import tempfile
import unittest

from tarjam import cli

BAD = """1
00:00:00,100 --> 00:00:00,500
هذه جملة طويلة جدا جدا جدا لا يمكن قراءتها في هذا الوقت القصير
"""

GOOD = """1
00:00:00,000 --> 00:00:03,000
مرحبا بالعالم
"""


def write(text):
    handle = tempfile.NamedTemporaryFile("w", suffix=".srt", delete=False, encoding="utf-8")
    handle.write(text)
    handle.close()
    return handle.name


class CheckCommandTests(unittest.TestCase):
    def test_good_file_exits_zero(self):
        path = write(GOOD)
        try:
            self.assertEqual(cli.main(["check", path, "--quiet"]), 0)
        finally:
            os.unlink(path)

    def test_bad_file_exits_one(self):
        path = write(BAD)
        try:
            self.assertEqual(cli.main(["check", path, "--quiet"]), 1)
        finally:
            os.unlink(path)

    def test_reports_the_reason(self):
        path = write(BAD)
        try:
            import contextlib
            import io

            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                cli.main(["check", path])
            output = buffer.getvalue()
            self.assertIn("characters", output)
            self.assertIn("characters/second", output)
        finally:
            os.unlink(path)

    def test_missing_file_is_an_error(self):
        self.assertEqual(cli.main(["check", "/tmp/definitely-not-here.srt"]), 2)


class ParserTests(unittest.TestCase):
    def test_no_command_prints_help(self):
        self.assertEqual(cli.main([]), 2)

    def test_burn_requires_two_arguments(self):
        with self.assertRaises(SystemExit):
            cli.main(["burn", "only-one.mp4"])

    def test_layout_defaults(self):
        parser = cli.build_parser()
        args = parser.parse_args(["check", "x.srt"])
        options = cli._layout_options(args)
        self.assertEqual(options.max_chars, 42)
        self.assertEqual(options.max_lines, 2)
        self.assertEqual(options.max_cps, 17.0)

    def test_burn_bidi_flag(self):
        parser = cli.build_parser()
        args = parser.parse_args(["burn", "a.mp4", "b.srt", "--bidi", "off"])
        self.assertEqual(args.bidi, "off")


if __name__ == "__main__":
    unittest.main()
