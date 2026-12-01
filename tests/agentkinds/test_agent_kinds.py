"""check-agent-tools.py: every agent has a kind, and its tools fit the kind. An agent with no `tools:` line
gets every tool, a reviewer with Write can change the code it judges, and a new agent nobody classed slips
past both; each is planted here the way it would arrive in a pull request."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "ci" / "check-agent-tools.py"
GUARD = "hooks:\n  PreToolUse:\n    - matcher: Bash\n      hooks:\n        - type: command\n          command: python3 ~/.claude/hooks/read-only-guard.py{mode}\n"


def agent(folder, name, tools, guard=None):
    head = f"---\nname: {name}\ndescription: test\n"
    if tools is not None:
        head += f"tools: {tools}\n"
    head += "model: opus\n"
    if guard is not None:
        head += GUARD.format(mode=f" {guard}" if guard else "")
    (folder / f"{name}.md").write_text(head + "---\n\nBody.\n", encoding="utf-8")


def check(folder, kinds):
    kinds_file = folder.parent / "kinds.json"
    kinds_file.write_text(json.dumps(kinds), encoding="utf-8")
    done = subprocess.run([sys.executable, str(SCRIPT), "--agents", str(folder), "--kinds", str(kinds_file)],
                          capture_output=True, text=True, encoding="utf-8")
    return done.returncode, done.stdout + done.stderr


class Kinds(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.mkdtemp(prefix="kinds "))
        self.addCleanup(shutil.rmtree, root, True)
        self.agents = root / "agents"
        self.agents.mkdir()

    def test_what_each_kind_may_hold_passes(self):
        agent(self.agents, "reviewer", "Read, Grep, Glob")
        agent(self.agents, "shell-reviewer", "Read, Grep, Glob, Bash", guard="")
        agent(self.agents, "tester", "Read, Grep, Glob, Write, Edit, Bash", guard="qa")
        agent(self.agents, "writer", "Read, Write, Edit, Grep, Glob")
        agent(self.agents, "builder", "Read, Write, Edit, Bash, Grep, Glob, mcp__proven-roslyn")
        agent(self.agents, "lead", "Read, Write, Edit, Bash, Grep, Glob, Agent")
        code, out = check(self.agents, {"reviewer": "reviewer", "shell-reviewer": "reviewer", "tester": "test-writer",
                                        "writer": "writer", "builder": "builder", "lead": "lead"})
        self.assertEqual(0, code, out)

    def test_story_a_reviewer_given_write_in_a_pull_request_fails(self):
        # Given a reviewer that someone gave Edit "to fix the small things"
        agent(self.agents, "reviewer", "Read, Grep, Glob, Edit")
        # When CI checks the agents, then it fails and names the tool
        code, out = check(self.agents, {"reviewer": "reviewer"})
        self.assertEqual(1, code)
        self.assertIn("reviewer.md is a reviewer but has Edit", out)

    def test_a_shell_without_its_guard_fails(self):
        agent(self.agents, "reviewer", "Read, Grep, Bash")
        agent(self.agents, "tester", "Read, Write, Bash", guard="")
        code, out = check(self.agents, {"reviewer": "reviewer", "tester": "test-writer"})
        self.assertEqual(1, code)
        self.assertIn("reviewer.md has Bash without read-only-guard.py", out)
        self.assertIn("tester.md has Bash or Write without read-only-guard.py qa", out)

    def test_no_tools_line_means_every_tool_and_fails(self):
        agent(self.agents, "builder", None)
        code, out = check(self.agents, {"builder": "builder"})
        self.assertEqual(1, code)
        self.assertIn("builder.md has no tools: line, so it gets every tool", out)

    def test_story_a_new_agent_nobody_classed_fails(self):
        # Given a new agent added with no kind
        agent(self.agents, "helper", "Read, Grep")
        # Then CI asks for one, and a kind that names no agent is flagged too
        code, out = check(self.agents, {"gone": "reviewer"})
        self.assertEqual(1, code)
        self.assertIn("helper.md has no kind", out)
        self.assertIn("'gone' has a kind but no agent", out)

    def test_only_a_lead_may_launch_agents_and_a_writer_has_no_shell(self):
        agent(self.agents, "builder", "Read, Write, Bash, Agent")
        agent(self.agents, "writer", "Read, Write, Bash")
        code, out = check(self.agents, {"builder": "builder", "writer": "writer"})
        self.assertEqual(1, code)
        self.assertIn("builder.md is a builder but has Agent", out)
        self.assertIn("writer.md is a writer but has Bash", out)

    def test_the_repos_own_agents_pass(self):
        done = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
