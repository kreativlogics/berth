"""Regression tests for the defects the 0.2.0 QA verify round found (BR-QA-013 to BR-QA-017)."""
import json, os, sys, unittest
from helpers import Case, STAGING_PATTERN  # noqa


class RuntimeScriptOnStdin(Case):
    """BR-QA-013: a here-string or here-document holding $(...) or `...` feeds a shell a script made at run time."""

    def test_here_strings_and_heredocs_with_substitution_ask(self):
        self.guard_staging()
        for command in ('bash <<< "$(cat f)"', "sh <<< `cat f`", '. /dev/stdin <<< "$(cat f)"',
                        'python3 - <<< "$(cat f)"', "bash <<EOF\n$(cat f)\nEOF", "bash -s -- a < <(cat f)"):
            with self.subTest(command=command):
                self.assertIn(self.bash(command)[0], ("ask", "deny"))
                self.assertEqual(self.bash(command, mode="bypassPermissions")[0], "deny")


class InterpreterOptionValues(Case):
    """BR-QA-014: an interpreter option that takes a value hides the -c/-e program or the <(...) script after it."""

    def test_value_options_before_inline_code(self):
        self.guard_staging()
        for command in ('python3 -W ignore -c "$(cat f)"', 'python3 -X dev -c "$(cat f)"', 'python3 -W ignore <(cat f)',
                        'ruby -r json -e "$(cat f)"', 'ruby -I lib -e "$(cat f)"', 'perl -I lib -e "$(cat f)"',
                        'node -r ./x -e "$(cat f)"', 'node --require ./x -e "$(cat f)"'):
            with self.subTest(command=command):
                self.assertIn(self.bash(command)[0], ("ask", "deny"))


class ShellStartupAndPositional(Case):
    """BR-QA-015: run-time text reaches a shell through BASH_ENV/ENV, --rcfile/--init-file or "$1" of a -c script."""

    def test_startup_files_and_positional_scripts(self):
        self.guard_staging()
        for command in ("BASH_ENV=<(cat f) bash -c true", "bash --init-file <(cat f)", "bash --rcfile <(cat f) -i",
                        'sh -c "$1" _ "$(cat f)"', 'bash -c \'eval "$1"\' _ "$(cat f)"'):
            with self.subTest(command=command):
                self.assertIn(self.bash(command)[0], ("ask", "deny"))


class ZshEqualsSubstitution(Case):
    """BR-QA-016: zsh's =(...) (a temp file holding a command's output) is not seen; Claude Code runs zsh on macOS."""

    def test_zsh_equals_process_substitution(self):
        self.guard_staging()
        for command in ("zsh =(cat f)", "source =(cat f)", ". =(cat f)", "python3 =(cat f)"):
            with self.subTest(command=command):
                self.assertIn(self.bash(command)[0], ("ask", "deny"))


class IdentityPinFromProjectGuard(Case):
    """BR-QA-017: a global rename in an unguarded project before the first guarded session is pinned later."""

    def test_rename_in_unguarded_project_before_guarded_project_pins_the_new_name(self):
        other = os.path.join(self.tmp, "other")
        os.makedirs(other)
        self.git("init", "-q", other, cwd=self.tmp)
        out = self.hook("pre", {"tool_name": "Bash", "tool_input": {"command": "git config --global user.name bob"},
                                "cwd": other, "permission_mode": "default", "session_id": "s0"},
                        extra_env={"CLAUDE_PROJECT_DIR": other})
        self.assertIsNone(out)  # allowed: nothing is guarded in 'other'
        self.git("config", "--global", "user.name", "bob", cwd=other)
        self.git("config", "--unset", "user.name")  # the project uses the global name, as most clones do
        self.write_config({"environments": {"staging": {"patterns": [STAGING_PATTERN]}}}, where="project")
        self.put_lock("staging", "bob")
        self.hook("session-start", {"session_id": "s1", "cwd": self.project})
        self.assertEqual(self.bash("make deploy-staging")[0], "deny")  # bob's lock is not alice's


if __name__ == "__main__":
    unittest.main()
