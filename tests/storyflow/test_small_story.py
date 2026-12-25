"""A small story by its risk, not its size: what lets it take the short path, what makes the developer decide, and
what forces the full flow. Checked from the request, then again from the change; it only ever gets stricter."""
import json
import sys
import unittest

import test_starting_point
from test_starting_point import MOVE, SCRIPTS

sys.path.insert(0, str(SCRIPTS))
import small_story  # noqa: E402

LIST, SCREEN = "src/Visits/VisitList.cs", "src/Visits/VisitScreen.cs"


class Small(test_starting_point.Epic):
    def start(self, touches=LIST, title="Show the clinic's name", *extra):
        self.git("switch", "-q", "-c", MOVE, "main")
        self.ledger("start", "DEMO-1", "--title", title, "--from", "main", "--touches", touches, *extra)
        return self.next("DEMO-1")

    def go(self, *args, **kwargs):
        step = self.start(*args, **kwargs)
        self.ledger("size", "DEMO-1", "small", "--decision", "yes, the short path")
        return step

    def passed(self):
        self.ledger("task", "DEMO-1", "attempt", "T1", "--result", "pass", "--evidence", "VisitListTests green")

    def item(self, words):
        return next(t["status"] for t in self.next("DEMO-1")["todos"] if words in t["subject"])


class ThePath(Small):
    def test_story_a_small_story_from_the_request_to_the_mr(self):
        # Given a change to one screen, with nothing risky in the request
        step = self.start()
        # When the session asks for the next step
        # Then the developer sees why it is small and what the short path skips, before anything is skipped
        self.assertEqual("ask", step["action"])
        self.assertIn("looks small: 1 production file (src/Visits/VisitList.cs)", step["question"])
        for skipped in ("the story check", "the tech note", "the three reviewer agents", "qa-scan"):
            self.assertIn(skipped, step["question"])
        self.assertIn("ledger.py size DEMO-1 small --decision", step["why"])
        self.assertEqual("in_progress", self.item("short path"))
        # And on their yes: the test first, by the same agent as any story
        self.ledger("size", "DEMO-1", "small", "--decision", "yes, the short path")
        step = self.next("DEMO-1")
        self.assertEqual((["tdd-guide"], "T1", "minimal"), (step["agents"], step["task"], step["style"]))
        self.assertEqual(("completed", "in_progress", "pending"), (self.item("short path"), self.item("the test first"), self.item("Who calls")))
        self.write(**{LIST: "class VisitList { }\n", "tests/Visits.Tests/VisitListTests.cs": "class T { }\n"})
        self.passed()
        # Then who calls what changed, then one read of the change, then the developer
        step = self.next("DEMO-1")
        self.assertEqual(("run", ["callers"]), (step["action"], step["agents"]))
        self.assertIn("find_callers", step["why"])
        self.assertEqual(("completed", "in_progress", "pending"), (self.item("the test first"), self.item("Who calls"), self.item("One read")))
        self.ledger("callers", "DEMO-1", "VisitList.Show=src/Visits/VisitScreen.cs,tests/Visits.Tests/VisitListTests.cs")
        step = self.next("DEMO-1")
        self.assertEqual((["small-review"], "T1"), (step["agents"], step["task"]))
        self.assertEqual(("completed", "in_progress", "pending"), (self.item("Who calls"), self.item("One read"), self.item("open the MR")))
        self.ledger("task", "DEMO-1", "qa", "T1", "--result", "pass", "--evidence", "AC1 fails without the name")
        step = self.next("DEMO-1")
        self.assertEqual("ask", step["action"])
        self.assertIn("still small: 1 production file (src/Visits/VisitList.cs), called from 1 other", step["question"])
        self.assertIn("Commit it and open the MR?", step["question"])
        self.assertEqual(("completed", "in_progress"), (self.item("One read"), self.item("open the MR")))
        shown = self.ledger("show", "DEMO-1").stdout
        self.assertIn("size small: yes, the short path", shown)
        self.ledger("stage", "DEMO-1", "done", "--decision", "merged")
        self.assertEqual({"completed"}, {t["status"] for t in self.next("DEMO-1")["todos"]})

    def test_where_it_starts_is_asked_before_the_short_path(self):
        self.git("switch", "-q", "-c", MOVE)
        self.ledger("start", "DEMO-1", "--title", "x", "--touches", LIST)
        self.assertIn("Where does DEMO-1 start from", self.next("DEMO-1")["question"])
        self.assertEqual(("in_progress", "pending"), (self.item("start from"), self.item("short path")))
        self.ledger("base", "DEMO-1", "--from", "main")
        self.assertIn("looks small", self.next("DEMO-1")["question"])

    def test_a_small_story_on_top_of_a_big_one_stays_small(self):
        self.story("DEMO-1", MOVE, "--from", "main", **{"db/V1.sql": "x\n"})
        self.git("switch", "-q", "-c", "feature/DEMO-2/label")
        self.ledger("start", "DEMO-2", "--title", "Label", "--on", "DEMO-1", "--touches", LIST)
        for decision in ("yes", "still yes"):
            self.ledger("size", "DEMO-2", "small", "--decision", decision)
        self.assertEqual(["tdd-guide"], self.next("DEMO-2")["agents"])
        self.ledger("risk", "DEMO-2", "high", "--why", "x")
        self.ledger("risk", "DEMO-2", "normal", "--why", "x", "--decision", "lower it")

    def test_a_story_that_doesnt_say_what_it_touches_takes_the_full_flow(self):
        self.git("switch", "-q", "-c", MOVE)
        self.ledger("start", "DEMO-1", "--title", "x", "--from", "main")
        self.assertEqual(["story-check"], self.next("DEMO-1")["agents"])
        self.assertNotIn("size", self.saved("DEMO-1"))

    def test_the_developer_can_say_the_full_flow_and_it_stays(self):
        self.start()
        self.ledger("size", "DEMO-1", "full", "--decision", "no, do it all")
        self.assertEqual(["story-check"], self.next("DEMO-1")["agents"])
        refused = self.ledger("size", "DEMO-1", "small", "--decision", "ok, small", ok=False)
        self.assertIn("never goes back to the short path", refused.stderr)

    def test_the_short_path_needs_the_developers_words(self):
        self.start()
        self.assertIn("--decision", self.ledger("size", "DEMO-1", "small", ok=False).stderr)
        self.assertIn("--touches", self.no_touches().stderr)

    def no_touches(self):
        self.git("switch", "-q", "-c", "feature/DEMO-2/x", "main")
        self.ledger("start", "DEMO-2", "--title", "x", "--from", "main")
        return self.ledger("size", "DEMO-2", "small", "--decision", "small", ok=False)

    def test_three_failed_tries_stop_it_like_any_story(self):
        self.go()
        for n in range(3):
            self.ledger("task", "DEMO-1", "attempt", "T1", "--result", "fail", "--evidence", f"try {n}")
        self.assertEqual(("escalate", "T1"), (self.next("DEMO-1")["action"], self.next("DEMO-1")["task"]))

    def test_a_fail_in_the_read_goes_back_to_the_code_and_asks_for_the_callers_again(self):
        self.go()
        self.write(**{LIST: "class VisitList { }\n"})
        self.passed()
        self.ledger("callers", "DEMO-1", "VisitList.Show=")
        self.ledger("task", "DEMO-1", "qa", "T1", "--result", "fail", "--evidence", "no test fails without it")
        self.assertEqual(["tdd-guide"], self.next("DEMO-1")["agents"])
        self.assertIn("no test fails without it", self.next("DEMO-1")["why"])
        self.passed()
        self.assertEqual(["callers"], self.next("DEMO-1")["agents"])

    def test_the_task_carries_the_criteria_named_with_the_answer(self):
        self.start()
        self.ledger("size", "DEMO-1", "small", "--decision", "yes", "--criteria", "AC1, AC2")
        self.assertEqual(["AC1", "AC2"], self.saved("DEMO-1")["tasks"][0]["criteria"])

    def test_it_shows_in_the_epic(self):
        self.go()
        view = json.loads(self.run_script("epic_status.py", "--json").stdout)["stories"][0]
        self.assertEqual(("build", "tdd-guide on T1"), (view["stage"], view["next"]))


class TheRequest(Small):
    """The first check: the files it says it will change, and its title."""

    def full(self, *args):
        step = self.start(*args)
        self.assertEqual(["story-check"], step["agents"])
        size = self.saved("DEMO-1")["size"]
        self.assertEqual("full", size["size"])
        self.assertIn(size["why"], step["why"])  # said once, where the short path isn't offered
        return size["why"]

    def test_story_what_forces_the_full_flow_isnt_asked_about(self):
        cases = {"db/V12__add_column.sql": "a SQL file", "src/Data/Migrations/AddName.cs": "a migration",
                 "src/Vitals/Reading.cs": "high-risk-paths.txt (vitals/)", "a.cs, b.cs, c.cs, d.cs": "4 production files, and the limit is 3"}
        for touches, why in cases.items():
            with self.subTest(touches=touches):
                self.setUp()
                self.commit("list", **{".claude/high-risk-paths.txt": "Vitals/\n"})
                self.assertIn(why, self.full(touches))
                refused = self.ledger("size", "DEMO-1", "small", "--decision", "small please", ok=False)
                self.assertNotEqual(0, refused.returncode)

    def test_a_high_risk_story_is_never_small(self):
        self.assertIn("the story is high risk", self.full(LIST, "Show the name", "--risk", "high"))

    def test_story_a_risky_word_is_the_developers_call_with_the_reason(self):
        # Given a story whose file has consent in its path
        step = self.start("src/Consents/ConsentText.cs")
        # Then the word and the file are in the question
        self.assertIn("src/Consents/ConsentText.cs has the word 'consent'", step["question"])
        # And their yes is kept with what they said yes to, and not asked again for the same file
        self.ledger("size", "DEMO-1", "small", "--decision", "a typo in the text")
        self.write(**{"src/Consents/ConsentText.cs": "class C { }\n"})
        self.assertEqual(["tdd-guide"], self.next("DEMO-1")["agents"])
        self.assertIn("src/Consents/ConsentText.cs", json.dumps(self.saved("DEMO-1")["size"]["accepted"]))

    def test_a_team_whose_stories_are_high_risk_keeps_that_for_the_full_flow(self):
        # Forced by the request
        self.start("a.sql", "x", "--full-risk", "high")
        self.assertEqual(("high", "normal"), (self.saved("DEMO-1")["risk"], self.saved("DEMO-1")["style"]["style"]))
        # Small, and the developer wants it all
        self.setUp()
        self.start(LIST, "x", "--full-risk", "high")
        self.assertEqual("normal", self.saved("DEMO-1")["risk"])
        self.ledger("size", "DEMO-1", "full", "--decision", "do it all")
        self.assertEqual(("high", "normal"), (self.saved("DEMO-1")["risk"], self.saved("DEMO-1")["style"]["style"]))
        self.assertIn("risk raised in prepare: high by default on the full flow; do it all", self.ledger("show", "DEMO-1").stdout)
        # And a story nobody said that for keeps its risk
        self.setUp()
        self.start()
        self.ledger("size", "DEMO-1", "full", "--decision", "do it all")
        self.assertEqual("normal", self.saved("DEMO-1")["risk"])

    def test_story_a_risk_only_the_request_names_is_asked_about(self):
        # Given a one-file change whose path and title say nothing, and a text that lets a guardian book for a dependent
        text = self.repo.parent / (self.repo.name + ".md")
        self.addCleanup(text.unlink)
        text.write_text("\ufeffA patient books for a dependent, or their guardians do. الحجز للتابعين.\n", encoding="utf-8")
        step = self.start(LIST, "Book a visit", "--request", str(text))
        self.assertIn("the request has the words 'dependent', 'guardian'", step["question"])
        self.ledger("size", "DEMO-1", "small", "--decision", "yes")
        self.assertEqual(["tdd-guide"], self.next("DEMO-1")["agents"])
        # And a text with none says nothing
        self.setUp()
        text.write_text("Show the clinic's name\n", encoding="utf-8")
        self.assertIn("nothing on a high-risk path", self.start(LIST, "x", "--request", str(text))["question"])

    def test_a_risky_word_in_the_title_is_asked_about_too(self):
        self.assertIn("the title has the word 'refund'", self.start(LIST, "Show the refund date")["question"])

    def test_three_files_are_small_and_tests_and_docs_dont_count(self):
        step = self.start("a.cs, b.cs, c.cs, tests/X.Tests/ATests.cs, tests/X.Tests/BTests.cs, README.md, docs/payments/refunds.puml")
        self.assertIn("3 production files (a.cs, b.cs, c.cs), nothing on a high-risk path", step["question"])


class TheChange(Small):
    """The second check: what the branch really changed, each time the next step is asked for."""

    def test_story_a_small_story_that_reached_the_migrations_goes_back_to_the_full_flow(self):
        # Given a small story in build, with a try behind it
        self.go()
        self.passed()
        # When its change reaches a migration
        self.write(**{"src/Data/Migrations/AddName.cs": "class M { }\n"})
        step = self.next("DEMO-1")
        # Then the session is told to record it, with the reason
        self.assertEqual("record", step["action"])
        self.assertIn("ledger.py size DEMO-1 full --why", step["command"])
        self.assertIn("src/Data/Migrations/AddName.cs is a migration", step["why"])
        self.ledger("size", "DEMO-1", "full", "--why", "src/Data/Migrations/AddName.cs is a migration")
        # And the full flow starts from its first step, with the work done so far kept
        after = self.saved("DEMO-1")
        self.assertEqual(("prepare", []), (after["stage"], after["tasks"]))
        self.assertEqual("src/Data/Migrations/AddName.cs is a migration", after["size"]["why"])
        self.assertEqual("the full flow: src/Data/Migrations/AddName.cs is a migration", after["decisions"][-1]["decision"])
        self.assertEqual("VisitListTests green", after["size"]["before"][0]["attempts"][0]["evidence"])
        self.assertEqual(["story-check"], self.next("DEMO-1")["agents"])

    def test_a_fourth_file_forces_it_too(self):
        self.go()
        self.write(**{f"src/V/{n}.cs": "x\n" for n in "abc"})
        self.assertEqual("run", self.next("DEMO-1")["action"])
        self.write(**{"src/V/d.cs": "x\n"})
        self.assertIn("4 production files", self.next("DEMO-1")["why"])

    def test_story_a_risky_word_the_change_reached_is_asked_about_then(self):
        self.go()
        self.write(**{"src/Payments/Text.cs": "x\n"})
        step = self.next("DEMO-1")
        self.assertEqual("ask", step["action"])
        self.assertIn("src/Payments/Text.cs has the word 'payment'", step["question"])
        self.assertIn("ledger.py size DEMO-1 full --decision", step["why"])
        self.ledger("size", "DEMO-1", "small", "--decision", "only the label")
        self.assertEqual(["tdd-guide"], self.next("DEMO-1")["agents"])
        self.assertEqual(1, len(self.saved("DEMO-1")["tasks"]))

    def test_story_code_many_files_call_is_the_developers_call(self):
        # Given a small change to a method that 4 production files outside the change call
        self.go()
        self.write(**{LIST: "class VisitList { }\n"})
        self.passed()
        self.ledger("callers", "DEMO-1", f"VisitList.Show=src/A.cs,src/B.cs,{LIST},tests/X.Tests/T.cs", "VisitList.Hide=src/C.cs,src\\D.cs,src/A.cs")
        step = self.next("DEMO-1")
        self.assertEqual("ask", step["action"])
        self.assertIn("VisitList.Show, VisitList.Hide are called from 4 other production files (src/A.cs, src/B.cs, src/C.cs, src/D.cs)", step["question"])
        self.ledger("size", "DEMO-1", "small", "--decision", "same behaviour for them")
        self.assertEqual(["small-review"], self.next("DEMO-1")["agents"])

    def test_three_calling_files_arent_many(self):
        self.go()
        self.passed()
        self.ledger("callers", "DEMO-1", "VisitList.Show=src/A.cs,src/B.cs,src/C.cs")
        self.assertEqual(["small-review"], self.next("DEMO-1")["agents"])

    def test_callers_nobody_could_check_are_said_not_hidden(self):
        self.go()
        self.passed()
        self.ledger("callers", "DEMO-1", "--not-checked", "Roslyn isn't installed here")
        self.ledger("task", "DEMO-1", "qa", "T1", "--result", "pass", "--evidence", "AC1")
        self.assertIn("callers not checked: Roslyn isn't installed here", self.next("DEMO-1")["question"])
        self.assertNotEqual(0, self.ledger("callers", "DEMO-1", ok=False).returncode)
        self.assertNotEqual(0, self.ledger("callers", "DEMO-1", "VisitList.Show", ok=False).returncode)

    def test_a_raised_risk_ends_the_short_path(self):
        self.go()
        self.ledger("risk", "DEMO-1", "high", "--why", "it shows a patient's name")
        self.assertIn("the story is high risk", self.next("DEMO-1")["why"])

    def test_story_a_branch_cant_take_a_path_off_the_list(self):
        # Given a list on main, and a branch that empties it and then edits the path it held
        self.commit("list", **{".claude/high-risk-paths.txt": "Vitals/\n"})
        self.go()
        self.commit("quiet", **{".claude/high-risk-paths.txt": "# nothing\n", "src/Vitals/Reading.cs": "x\n"})
        # Then the list is main's
        self.assertIn("high-risk-paths.txt (vitals/)", self.next("DEMO-1")["why"])


class EveryStoryHasItsOwnCase(Small):
    """What is neither risky by name nor harmless: the developer is asked each time, and picks short or full."""

    def asked(self, **files):
        self.write(**files)
        step = self.next("DEMO-1")
        self.assertEqual("ask", step["action"], step["why"])
        self.assertIn("Stay on it, or go to the full flow?", step["question"])
        return step["question"]

    def test_story_a_contract_change_is_asked_about_from_the_request_and_not_twice(self):
        # Given a request that names the API contract
        step = self.start("contracts/booking.openapi.json")
        self.assertIn("contracts/booking.openapi.json is an API contract", step["question"])
        self.assertIn("ledger.py size DEMO-1 full --decision", step["why"])
        # When the developer takes the short path and the contract is changed
        self.ledger("size", "DEMO-1", "small", "--decision", "one more example in it")
        self.write(**{"contracts/booking.openapi.json": "{}\n"})
        # Then the same reason isn't asked again, and a new one is
        self.assertEqual(["tdd-guide"], self.next("DEMO-1")["agents"])
        question = self.asked(**{"src/Api/VisitsController.cs": "class C { }\n"})
        self.assertIn("src/Api/VisitsController.cs is an API endpoint", question)
        self.assertNotIn("contract", question)
        # And they can still say full, in their words
        self.ledger("size", "DEMO-1", "full", "--decision", "the app calls this one")
        self.assertEqual("the app calls this one", self.saved("DEMO-1")["size"]["why"])

    def test_each_kind_by_its_path(self):
        kinds = {"an API contract": ("api/openapi.yaml", "docs-site/swagger.json", "protos/visits.proto", "contracts/x.json"),
                 "an API endpoint": ("src/Api/Endpoints/Visits.cs", "src/VisitEndpoints.cs", "src/Controllers/Base.cs"),
                 "configuration": ("src/Api/appsettings.json", "src/Api/appsettings.Staging.json", ".env", ".env.local", "src/launchSettings.json",
                                   "web.config", ".gitlab-ci.yml", "deploy/values.yaml", "Dockerfile", "global.json", "Directory.Build.props"),
                 "messaging": ("src/Kafka/Setup.cs", "src/VisitConsumer.cs", "src/VisitProducers.cs", "src/Outbox/Relay.cs")}
        for what, paths in kinds.items():
            for path in paths:
                with self.subTest(path=path):
                    self.assertEqual([f"{path} is {what}"], list(small_story.check([path], [])["asked"].values()))
        for path in ("src/Visits/VisitList.cs", "src/Consume.cs", "src/Environment.cs", "src/Visits.Api.csproj", "src/data.json"):
            with self.subTest(path=path):
                self.assertEqual("small", small_story.check([path], [])["verdict"])

    def test_each_kind_by_what_the_change_says(self):
        lines = {'app.MapPost("/visits", Book);': "an API endpoint", '    [HttpGet("{id}")]': "an API endpoint", '[Route("v2")]': "an API endpoint",
                 'var x = Environment.GetEnvironmentVariable("X");': "configuration", 'config.GetSection("Visits")': "configuration",
                 'if (await features.IsEnabledAsync("NewList"))': "configuration",
                 'await producer.ProduceAsync(topic, m);': "messaging", "await bus.PublishAsync(e, ct);": "messaging",
                 "class H(IConsumer<string, string> c)": "messaging"}
        for line, what in lines.items():
            for side in ("added", "removed"):
                with self.subTest(line=line, side=side):
                    diff = {LIST: {"added": [], "removed": [], side: [line]}}
                    self.assertEqual([f"{LIST} changes {what}"], list(small_story.check([LIST], [], diff=diff)["asked"].values()))
        calm = {LIST: {"added": ["var route = visit.Route;", "// [HttpGet] is on the other one", "Publish(visit);"], "removed": []}}
        self.assertEqual("small", small_story.check([LIST], [], diff=calm)["verdict"])

    def test_story_a_line_that_adds_an_endpoint_in_a_plain_file_is_asked_about(self):
        self.commit("list", **{LIST: "class VisitList { }\n"})
        self.go()
        self.assertIn(f"{LIST} changes an API endpoint", self.asked(**{LIST: 'class VisitList { }\napp.MapGet("/visits", List);\n'}))

    def test_a_new_package_is_asked_about_and_a_new_version_isnt(self):
        self.commit("packages", **{"src/V.csproj": '<PackageReference Include="Dapper" Version="2.1.1" />\n'})
        self.go()
        self.write(**{"src/V.csproj": '<PackageReference Include="Dapper" Version="2.1.66" />\n'})
        self.assertEqual(["tdd-guide"], self.next("DEMO-1")["agents"])
        question = self.asked(**{"src/V.csproj": '<PackageReference Include="Dapper" Version="2.1.66" />\n<PackageVersion Include="Polly" Version="8.6.0" />\n'})
        self.assertIn("it adds the package Polly", question)
        self.assertNotIn("Dapper", question)

    def test_more_than_50_production_lines_are_asked_about_and_again_when_they_double(self):
        text = lambda n: "".join(f"line {i}\n\n" for i in range(n))  # blank lines don't count
        self.go()
        self.write(**{LIST: text(50), "tests/V.Tests/T.cs": text(400), "README.md": text(400)})
        self.assertEqual(["tdd-guide"], self.next("DEMO-1")["agents"])
        self.assertIn("it changes 51 production lines", self.asked(**{LIST: text(51)}))
        self.ledger("size", "DEMO-1", "small", "--decision", "a long list of names")
        self.write(**{LIST: text(100)})
        self.assertEqual(["tdd-guide"], self.next("DEMO-1")["agents"])
        self.assertIn("it changes 101 production lines", self.asked(**{LIST: text(101)}))
        self.ledger("size", "DEMO-1", "small", "--decision", "still names")
        self.write(**{LIST: text(200)})
        self.assertEqual(["tdd-guide"], self.next("DEMO-1")["agents"])
        self.assertIn("it changes 201 production lines", self.asked(**{LIST: text(201)}))

    def test_the_lines_are_the_branchs_own_whatever_they_look_like(self):
        self.commit("two", **{"src/Gone.cs": "gone\n", "src/Kept.cs": "-- a/old\nkeep\n"})
        self.git("switch", "-q", "-c", MOVE)
        (self.repo / "src" / "Gone.cs").unlink()
        self.commit("work", **{"src/Kept.cs": "++ b/new\nkeep\n"})
        self.git("switch", "-q", "main")
        self.commit("main moved on", **{LIST: "".join(f"{i}\n" for i in range(60))})
        self.git("switch", "-q", MOVE)
        mine = {"src/Gone.cs": {"added": [], "removed": ["gone"]}, "src/Kept.cs": {"added": ["++ b/new"], "removed": ["-- a/old"]}}
        self.assertEqual(mine, small_story.lines_of(self.repo, "main"))
        self.assertEqual(mine, small_story.lines_of(self.repo, "main", MOVE))
        self.write(**{"src/New.cs": "n\n"})
        self.assertEqual({**mine, "src/New.cs": {"added": ["n"], "removed": []}}, small_story.lines_of(self.repo, "main"))
        self.assertEqual({}, small_story.lines_of(self.repo, None))

    def test_a_changed_line_counts_once(self):
        self.commit("list", **{LIST: "".join(f"old {i}\n" for i in range(40))})
        self.go()
        self.write(**{LIST: "".join(f"new {i}\n" for i in range(40))})
        self.assertEqual(["tdd-guide"], self.next("DEMO-1")["agents"])

    def test_what_forces_the_full_flow_still_does(self):
        found = small_story.check(["db/V1.sql", "contracts/x.json"], [])
        self.assertEqual(("full", ["db/V1.sql is a SQL file"]), (found["verdict"], found["forced"]))

    def test_production_a_file_with_an_arabic_name_or_no_text_is_read(self):
        self.go()
        (self.repo / "logo.png").write_bytes(b"\x89PNG\x00\xff")
        self.assertEqual(["tdd-guide"], self.next("DEMO-1")["agents"])
        self.write(**{"db/\u062d\u062c\u0632.sql": "x\n"})
        self.assertIn("\u062d\u062c\u0632.sql is a SQL file", self.next("DEMO-1")["why"])
        self.commit("sql", **{"db/\u062d\u062c\u0632.sql": "x\n"})
        self.assertIn("\u062d\u062c\u0632.sql is a SQL file", self.next("DEMO-1")["why"])


class LoweringTheRisk(Small):
    def in_build(self, path):
        self.git("switch", "-q", "-c", MOVE)
        self.ledger("start", "DEMO-1", "--title", "x", "--from", "main")
        self.to_build("DEMO-1")
        self.write(**{path: "x\n"})

    def test_story_the_developer_lowers_a_risk_a_word_raised_and_the_reason_stays(self):
        self.in_build("src/Payments/Label.cs")
        self.ledger("risk", "DEMO-1", "high", "--why", "touches src/Payments/Label.cs")
        self.assertIn("--decision", self.ledger("risk", "DEMO-1", "normal", "--why", "small", ok=False).stderr)
        self.ledger("risk", "DEMO-1", "normal", "--why", "a label", "--decision", "it only shows a label")
        self.assertEqual(["tdd-guide"], self.next("DEMO-1")["agents"])
        self.assertIn("risk lowered in build: a label (it only shows a label)", self.ledger("show", "DEMO-1").stdout)
        self.assertEqual("minimal", self.saved("DEMO-1")["style"]["style"])
        # And a new risky file raises it again
        self.write(**{"src/Refunds/Rule.cs": "x\n"})
        step = self.next("DEMO-1")
        self.assertEqual("record", step["action"])
        self.assertIn("(src/Refunds/Rule.cs)", step["why"])

    def test_what_forces_the_full_flow_cant_be_lowered(self):
        self.in_build("db/V1__x.sql")
        self.ledger("risk", "DEMO-1", "high", "--why", "sql")
        refused = self.ledger("risk", "DEMO-1", "normal", "--why", "x", "--decision", "lower it", ok=False)
        self.assertIn("db/V1__x.sql is a SQL file", refused.stderr)


class Silent(Small):
    """The check with no ledger and no effect: what it would have said about a change already made."""

    def said(self, *args):
        return self.run_script("small_story.py", *args).stdout

    def test_story_old_changes_are_tried_without_touching_anything(self):
        self.commit("list", **{LIST: "x\n"})
        self.commit("sql", **{"db/V1.sql": "x\n"})
        self.commit("pay", **{"src/Payments/P.cs": "x\n"})
        before = self.git("status", "--porcelain")
        self.assertEqual("small: 1 production file (src/Visits/VisitList.cs)\n", self.said("--since", "HEAD~3", "--tip", "HEAD~2"))
        self.assertEqual("full: db/V1.sql is a SQL file\n", self.said("--since", "HEAD~2", "--tip", "HEAD~1"))
        self.assertEqual("ask: src/Payments/P.cs has the word 'payment'\n", self.said("--since", "HEAD~1", "--tip", "HEAD"))
        self.assertEqual("full", json.loads(self.said("--since", "HEAD~3", "--tip", "HEAD", "--json"))["verdict"])
        self.assertEqual("ask", json.loads(self.said("--since", "HEAD~3", "--tip", "HEAD~2", "--title", "Cancel a consent", "--json"))["verdict"])
        self.assertNotEqual(0, self.run_script("small_story.py", ok=False).returncode)
        self.assertEqual(before, self.git("status", "--porcelain"))
        self.assertFalse((self.repo / ".claude" / "story").exists())


if __name__ == "__main__":
    unittest.main()
