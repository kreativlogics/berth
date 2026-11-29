"""0.2.0 behaviour: deny wording, first-run line, CLI help, status outside git, detect dedupe, doctor, hooks.json."""

import json
import os
import shutil
import tempfile
import unittest

from helpers import BERTH, BERTHCFG, PLUGIN, Case
from berth import discover


class DenyWording(Case):
    def setUp(self):
        super().setUp()
        self.guard_staging()

    def test_free_names_lock_branch_and_claim_step(self):
        decision, reason = self.bash("make deploy-staging")
        self.assertEqual(decision, "deny")
        self.assertIn("nobody has claimed staging (no lock branch)", reason)
        self.assertIn("Claim it first: /berth:claim claim staging.", reason)
        self.assertNotIn("generic_patterns", reason, "a pattern match gets no generic hint")

    def test_held_says_wait_never_claim(self):
        self.put_lock("staging", "bob")
        decision, reason = self.bash("make deploy-staging")
        self.assertEqual(decision, "deny")
        self.assertIn("Do not try another way", reason)
        self.assertNotIn("Claim it first", reason)

    def test_expired_says_extend(self):
        self.put_lock("staging", "alice", hours=-0.5, created_hours_ago=1)
        decision, reason = self.bash("make deploy-staging")
        self.assertEqual(decision, "deny")
        self.assertIn("Extend it: /berth:claim extend staging.", reason)

    def test_generic_only_match_names_the_way_out(self):
        decision, reason = self.bash("./deploy.sh staging")
        self.assertEqual(decision, "deny")
        self.assertIn("matched by deploy words, not by one of your patterns", reason)
        self.assertIn("Not a deploy? /berth:config explain generic_patterns.", reason)

    def test_several_environments_each_get_a_claim_step(self):
        self.write_config({"environments": {
            "staging": {"patterns": [r"^make (.* )?deploy-staging(\s|$)"]},
            "qa": {"patterns": [r"^make (.* )?deploy-qa(\s|$)"]}}})
        decision, reason = self.bash("make deploy-staging && make deploy-qa")
        self.assertEqual(decision, "deny")
        self.assertIn("Claim each first", reason)
        self.assertIn("/berth:claim claim staging", reason)
        self.assertIn("/berth:claim claim qa", reason)


class FirstRun(Case):
    def start(self):
        return self.hook("session-start", {"session_id": "s1", "cwd": self.project, "source": "startup",
                                           "hook_event_name": "SessionStart"})

    def put_makefile(self):
        with open(os.path.join(self.project, "Makefile"), "w") as fh:
            fh.write("deploy-staging:\n\t./ship staging\n")

    def test_line_once_per_day(self):
        self.put_makefile()
        out = self.start()
        self.assertIn("deploy targets (staging) that nothing guards yet", out["systemMessage"])
        self.assertIn("/berth:config init", out["systemMessage"])
        self.assertIsNone(self.start(), "shown at most once per project per day")

    def test_silent_without_deploy_files(self):
        self.assertIsNone(self.start())

    def test_silent_when_something_is_guarded(self):
        self.put_makefile()
        self.guard_staging()
        out = self.start()
        self.assertNotIn("nothing guards yet", json.dumps(out or {}))


class Cli(Case):
    def test_help_lists_subcommands_and_exit_codes(self):
        for script, words in ((BERTH, ["status", "claim", "extend", "release", "takeover"]),
                              (BERTHCFG, ["show", "explain", "set", "detect", "init", "doctor"])):
            res = self.run_script(script, "--help")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("Exit codes:", res.stdout)
            for word in words:
                line = [l for l in res.stdout.splitlines() if l.strip().startswith(word + " ")]
                self.assertTrue(line and len(line[0].split()) > 1, "%s has no description" % word)

    def test_status_outside_git_nothing_guarded(self):
        outside = tempfile.mkdtemp(prefix="berth-nogit-")
        self.addCleanup(shutil.rmtree, outside, True)
        res = self.cli("status", cwd=outside, extra_env={"CLAUDE_PROJECT_DIR": outside})
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("not in a git repository", res.stdout)
        self.assertEqual(len(res.stdout.strip().splitlines()), 1)

    def test_doctor_checks_fail_closed_hook(self):
        res = self.run_script(BERTHCFG, "doctor")
        self.assertIn("a PreToolUse hook that cannot run blocks the call", res.stdout)


class HooksFile(unittest.TestCase):
    def test_pretooluse_fails_closed(self):
        with open(os.path.join(PLUGIN, "hooks", "hooks.json")) as fh:
            hooks = json.load(fh)["hooks"]["PreToolUse"]
        for group in hooks:
            for hook in group["hooks"]:
                self.assertEqual(hook.get("onFailure"), "block")


class DetectDedupe(Case):
    def test_makefile_listed_once(self):
        with open(os.path.join(self.project, "Makefile"), "w") as fh:
            fh.write("deploy-staging:\n\t./ship\n")
        alias = os.path.join(self.project, "makefile")
        if not os.path.exists(alias):
            os.link(os.path.join(self.project, "Makefile"), alias)  # same file under two names, as on macOS
        found = discover.discover(self.project)
        self.assertEqual(len(found["staging"]["patterns"]), 1)
        self.assertEqual(len([s for s in found["staging"].get("sources", []) if s.lower() == "makefile"]), 1)


if __name__ == "__main__":
    unittest.main()
