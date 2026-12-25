"""grade.py: a copy that is wrong on purpose has to be caught, and by the check written for it."""
import unittest

import grade


def copy(**results):
    return {"built": True, "results": {k: (ok, "" if ok else "no") for k, ok in results.items()}}


class WrongOnPurpose(unittest.TestCase):
    manifest = {"findings": ["C01", "C02"], "regressions": ["R1"], "wrong": {"naive": ["C02"]}}

    def problems(self, naive):
        table = {"original": copy(C01=False, C02=False, R1=True), "reference": copy(C01=True, C02=True, R1=True)}
        return grade.problems(self.manifest, {**table, **({"naive": naive} if naive else {})})

    def test_story_a_tempting_fix_the_hidden_check_catches_is_what_the_fixture_is_for(self):
        self.assertEqual([], self.problems(copy(C01=True, C02=False, R1=True)))

    def test_a_tempting_fix_that_passes_means_the_check_sees_nothing(self):
        self.assertEqual(["naive C02 should fail: "], self.problems(copy(C01=True, C02=True, R1=True)))

    def test_it_has_to_be_wrong_only_where_it_says(self):
        self.assertEqual(["naive C01 should pass: no"], self.problems(copy(C01=False, C02=False, R1=True)))
        self.assertEqual(["naive R1 should pass: no"], self.problems(copy(C01=True, C02=False, R1=False)))

    def test_a_copy_that_isnt_there_is_a_problem_and_a_fixture_without_any_is_fine(self):
        self.assertEqual(["naive wasn't graded"], self.problems(None))
        self.assertEqual([], grade.problems({"findings": ["C01"], "regressions": []}, {"reference": copy(C01=True)}))


if __name__ == "__main__":
    unittest.main()
