import contextlib
import importlib.util
import io
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("budget", ROOT / "tools" / "ci" / "check-listing-budget.py")
budget = importlib.util.module_from_spec(spec)
spec.loader.exec_module(budget)


def claude_dir(skills=(), commands=()):
    """A .claude folder with skills {name: description} and commands {name: (description, hidden)}."""
    base = pathlib.Path(tempfile.mkdtemp()) / ".claude"
    for name, desc in dict(skills).items():
        (base / "skills" / name).mkdir(parents=True)
        (base / "skills" / name / "SKILL.md").write_text(f'---\nname: {name}\ndescription: "{desc}"\n---\nbody\n')
    for name, (desc, hidden) in dict(commands).items():
        (base / "commands").mkdir(parents=True, exist_ok=True)
        flag = "disable-model-invocation: true\n" if hidden else ""
        (base / "commands" / f"{name}.md").write_text(f'---\ndescription: "{desc}"\n{flag}---\nbody\n')
    return base


def settings(fraction):
    """A settings.json that gives the skill listing `fraction` of the window, or sets nothing when None."""
    import json
    path = pathlib.Path(tempfile.mkdtemp()) / "settings.json"
    path.write_text(json.dumps({} if fraction is None else {"skillListingBudgetFraction": fraction}))
    return path


def run(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = budget.main(list(args))
    return code, out.getvalue()


class ListingBudgetTests(unittest.TestCase):
    def test_a_short_listing_under_budget_passes(self):
        base = claude_dir({"caching": "Caching for .NET: HybridCache."}, {"tdd": ("Work test-first.", False)})
        code, out = run("--claude-dir", str(base), "--max-chars", "200")
        self.assertEqual(0, code, out)
        self.assertIn("2 entries", out)

    def test_a_command_hidden_from_the_model_isnt_counted(self):
        base = claude_dir({}, {"sleep": ("x" * 500, True), "tdd": ("Work test-first.", False)})
        code, out = run("--claude-dir", str(base), "--max-chars", "100")
        self.assertEqual(0, code, out)
        self.assertIn("1 entries", out)

    def test_a_long_description_is_named(self):
        base = claude_dir({"file-uploads": "y" * 300})
        code, out = run("--claude-dir", str(base), "--max-each", "180")
        self.assertEqual(1, code)
        self.assertIn("file-uploads: description is 300 characters", out)

    def test_story_descriptions_grow_back_past_the_budget_and_ci_says_so(self):
        # Given a core and a team layer whose descriptions are each short but add up past the budget
        core = claude_dir({f"core-{i}": "z" * 150 for i in range(10)})
        team = claude_dir({f"team-{i}": "z" * 150 for i in range(10)})
        # When the team layer counts its listing with the core's
        code, out = run("--claude-dir", str(core), "--claude-dir", str(team), "--max-chars", "2500")
        # Then it fails, saying by how much and what to do
        self.assertEqual(1, code)
        self.assertIn("over budget by", out)
        self.assertIn("disable-model-invocation", out)

    def test_story_the_listing_outgrows_what_claude_code_shows_and_ci_says_so(self):
        # Given settings that give the listing 0.027 of the window: on a 200K model about 16,740 characters,
        # 16,000 of them kept for Claude Code's own skills and a plugin or two
        room = settings(0.027)
        base = claude_dir({f"s{i}": "z" * 150 for i in range(10)})
        # When our skills take more than the 1,000 left
        code, out = run("--claude-dir", str(base), "--settings", str(room), "--max-chars", "99999")
        # Then it fails before a 200K model starts dropping our descriptions, naming the setting
        self.assertEqual(1, code)
        self.assertIn("skillListingBudgetFraction", out)

    def test_a_listing_inside_the_room_passes_and_shows_whats_left(self):
        base = claude_dir({"caching": "Caching for .NET: HybridCache."})
        code, out = run("--claude-dir", str(base), "--settings", str(settings(0.027)), "--max-chars", "200")
        self.assertEqual(0, code, out)
        self.assertIn("left in a 200K model's listing", out)

    def test_settings_without_the_budget_are_refused(self):
        base = claude_dir({"caching": "Caching for .NET: HybridCache."})
        code, out = run("--claude-dir", str(base), "--settings", str(settings(None)), "--max-chars", "200")
        self.assertEqual(1, code)
        self.assertIn("doesn't set skillListingBudgetFraction", out)

    def test_the_installed_settings_leave_room_for_a_team_layer(self):
        # The core alone may use its own budget; a layer gets the rest of the room, and that rest is real
        import json
        fraction = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))["skillListingBudgetFraction"]
        room = int(fraction * budget.SMALLEST_WINDOW * budget.CHARS_PER_TOKEN) - budget.RESERVE
        self.assertGreaterEqual(room - budget.MAX_CHARS, 8000)

    def test_the_repos_own_listing_fits(self):
        code, out = run()
        self.assertEqual(0, code, out)


if __name__ == "__main__":
    unittest.main()
