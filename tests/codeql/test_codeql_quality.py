import contextlib
import importlib.util
import io
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("codeql_quality", ROOT / "tools/ci/codeql-quality.py")
quality = importlib.util.module_from_spec(spec)
spec.loader.exec_module(quality)

# The shape `codeql bqrs decode --format=csv` gives for Telemetry/ExtractorInformation.ql: a header, then
# key,value rows, among them counts and the two percentages.
HEADER = '"key","value"\n'


def csv_with(**values):
    rows = ['"Number of files",120', '"Number of calls with call target",9800',
            '"Is extracted with build-mode set to \'none\'",0']
    names = {"calls": "Percentage of calls with call target", "types": "Percentage of expressions with known type"}
    rows += [f'"{names[k]}",{v}' for k, v in values.items()]
    tmp = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8")
    tmp.write(HEADER + "\n".join(rows) + "\n")
    tmp.close()
    return tmp.name


class CodeQLQuality(unittest.TestCase):
    def run_main(self, path):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = quality.main([path])
        return code, out.getvalue(), err.getvalue()

    def test_main_a_real_build_scores_above_the_line_passes(self):
        code, out, _ = self.run_main(csv_with(calls=99.2, types=98.7))
        self.assertEqual(code, 0)
        self.assertIn("| Calls with a resolved target | 99.2% | 85% |", out)

    def test_main_the_buildless_scan_seshat_measured_fails(self):
        # Given the default setup's scan: 80% of calls resolved, 89% of types known
        code, _, err = self.run_main(csv_with(calls=80.0, types=89.0))
        # Then the check fails on the calls, the way GitHub's warning did, and not on the types
        self.assertEqual(code, 1)
        self.assertIn("Calls with a resolved target: 80.0% is under 85%", err)
        self.assertNotIn("Expressions with a known type", err)

    def test_main_exactly_on_the_line_passes(self):
        self.assertEqual(self.run_main(csv_with(calls=85.0, types=85.0))[0], 0)

    def test_main_a_measure_the_query_did_not_give_fails(self):
        code, out, err = self.run_main(csv_with(calls=99.0))
        self.assertEqual(code, 1)
        self.assertIn("missing", out)
        self.assertIn("Expressions with a known type: the query gave no value", err)

    def test_main_no_file_argument_prints_usage(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(quality.main([]), 2)


if __name__ == "__main__":
    unittest.main()
