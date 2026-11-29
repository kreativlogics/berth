"""Regression tests for the defects the 0.2.0 QA verify round 2 found (BR-QA-018 to BR-QA-026); Verify4 holds the known gaps of round 4."""
import unittest

from helpers import Case  # noqa

TF = r"^terraform apply(\s.*)?\s-var-file=staging\.tfvars(\s|$)"


class _Asks(Case):
    def assertStops(self, commands):
        for command in commands:
            with self.subTest(command=command):
                self.assertIn(self.bash(command)[0], ("ask", "deny"))
                self.assertEqual(self.bash(command, mode="bypassPermissions")[0], "deny")


class ZshCommandNameSpellings(_Asks):
    """BR-QA-018: zsh runs `=prog` (EQUALS expansion to the program's path) and `- prog` (precommand modifier) as
    prog. berth reads the program as "=prog" or "-", so neither patterns nor the run-time script check apply."""

    def test_patterns_see_through_equals_and_dash(self):
        self.write_config({"environments": {"staging": {"patterns": [TF]}}, "generic_patterns": False})
        self.assertStops(["=terraform apply -var-file=staging.tfvars", "- terraform apply -var-file=staging.tfvars",
                          "sudo =terraform apply -var-file=staging.tfvars"])

    def test_runtime_scripts_behind_equals_and_dash(self):
        self.guard_staging()
        self.assertStops(["=bash <(cat f)", '=bash -c "$(cat f)"', "=sh =(cat f)", "nice -n 5 =bash <(cat f)",
                          "- bash <(cat f)", '- bash -c "$(cat f)"'])


class ScriptOnAnotherDescriptor(_Asks):
    """BR-QA-019: the script or start-up file is /dev/fd/N (or /dev/stdin) and fd N is fed by <(...), a
    here-string or a heredoc holding $(...)."""

    def test_fd_scripts_and_startup_files(self):
        self.guard_staging()
        self.assertStops(["bash /dev/fd/3 3< <(cat f)", "bash 3< <(cat f) /dev/fd/3", 'source /dev/fd/3 3<<< "$(cat f)"',
                          "bash /dev/fd/3 3<<EOF\n$(cat f)\nEOF", 'BASH_ENV=/dev/stdin bash -c true <<< "$(cat f)"',
                          "BASH_ENV=/dev/fd/3 bash -c true 3< <(cat f)", "env BASH_ENV=/dev/stdin bash -c true < <(cat f)"])


class RuntimeStdinIntoNestedCode(_Asks):
    """BR-QA-020: run-time stdin reaches a shell started by a -c script, xargs, or -c/-e code that reads stdin."""

    def test_nested_shells_read_outer_stdin(self):
        self.guard_staging()
        self.assertStops(['bash -c bash <<< "$(cat f)"', "bash -c 'source /dev/stdin' <<< \"$(cat f)\"",
                          "sh -c sh < <(cat f)", 'zsh -c zsh <<< "$(cat f)"', "bash -c 'python3 -' <<< \"$(cat f)\"",
                          'xargs -0 sh -c <<< "$(cat f)"'])

    def test_inline_code_reading_stdin(self):
        self.guard_staging()
        self.assertStops(['python3 -c "import sys;exec(sys.stdin.read())" <<< "$(cat f)"',
                          "python3 -c 'exec(input())' <<< \"$(cat f)\"",
                          'perl -e \'eval join "", <STDIN>\' <<< "$(cat f)"',
                          'node -e "eval(require(\'fs\').readFileSync(0,\'utf8\'))" < <(cat f)'])


class PipesFromRuntimeText(_Asks):
    """BR-QA-021: cat/tee pass a here-string or expanding heredoc on to a shell, or a shell reads from >(...)."""

    def test_pipes_and_output_substitution(self):
        self.guard_staging()
        self.assertStops(['cat <<< "$(cat f)" | bash', 'tee <<< "$(cat f)" | sh', "cat <<EOF | bash\n$(cat f)\nEOF",
                          'tee >(bash) <<< "$(cat f)" >/dev/null', "cat f > >(bash)"])


class InlineCodeReadingArgvByOtherNames(_Asks):
    """BR-QA-022: -c/-e code that runs its arguments without the names _ARGV_REF looks for."""

    def test_argv_aliases(self):
        self.guard_staging()
        self.assertStops(['python3 -c "import sys as s;exec(s.argv[1])" "$(cat f)"',
                          'python3 -c "exec(__import__(\'sys\').argv[1])" "$(cat f)"',
                          'perl -e \'eval shift\' "$(cat f)"', 'node -e "eval(process[\'argv\'][1])" "$(cat f)"',
                          'bash -c \'eval "${!#}"\' _ "$(cat f)"', 'bash -c \'for a; do eval "$a"; done\' _ "$(cat f)"',
                          "ruby -e 'eval ARGF.read' <(cat f)", 'perl -e \'eval join "", <>\' <(cat f)'])


class ModulesAndLaunchersThatRunAScript(_Asks):
    """BR-QA-023: python -m pdb/cProfile/profile/trace/timeit, deno run, bun run, uv run python (npx tsx by
    analogy) run the script or code that follows."""

    def test_script_running_modules_and_launchers(self):
        self.guard_staging()
        self.assertStops(["python3 -m cProfile <(cat f)", "python3 -m pdb <(cat f)", "python3 -m trace --trace <(cat f)",
                          'python3 -m timeit "$(cat f)"', "deno run <(cat f)", "deno run -A <(cat f)", "bun run <(cat f)",
                          "uv run python <(cat f)", 'uv run python -c "$(cat f)"', "npx tsx <(cat f)"])


class FindExecRuntimeScript(_Asks):
    """BR-QA-024: limits.md says berth reads what find -exec runs, but a shell it runs with -c "$(...)" is allowed."""

    def test_find_and_fd_exec(self):
        self.guard_staging()
        self.assertStops([r'find . -exec sh -c "$(cat f)" \;', 'find . -execdir bash -c "$(cat f)" {} +',
                          'fd -x sh -c "$(cat f)"'])


class CodeInShellVariables(_Asks):
    """BR-QA-025: bash runs code held in PS4 (with -x), PROMPT_COMMAND (interactive) and BASH_FUNC_name%% (an
    exported function that replaces the command); a literal deploy there is not read."""

    def test_literal_deploy_in_env_code(self):
        self.guard_staging(generic_patterns=False)
        self.assertStops(["PS4='$(make deploy-staging)' bash -xc true",
                          "PROMPT_COMMAND='make deploy-staging' bash -i </dev/null",
                          "env 'BASH_FUNC_true%%=() { make deploy-staging; }' bash -c true"])

    def test_ps4_even_with_generic_patterns(self):
        self.guard_staging()
        self.assertStops(["PS4='$(make deploy-staging)' bash -xc true"])


class MoreInterpreterNames(_Asks):
    """BR-QA-026: pypy, ipython and suffixed python names are interpreters."""

    def test_names(self):
        self.guard_staging()
        self.assertStops(['pypy3 -c "$(cat f)"', "ipython <(cat f)", 'python3-intel64 -c "$(cat f)"'])


class OrdinaryCommandsStillAllowed(Case):
    """Guard against over-fixing: these must stay allowed while staging is guarded."""

    def test_ordinary(self):
        self.guard_staging()
        for command in ("cat <<EOF\n$(date)\nEOF", "cat <<'EOF'\n$(cat f)\nEOF", "ls =(true)", "X=(a b); echo ${X[0]}",
                        "python3 -c 'print(1)' \"$(date)\"", 'bash -c "echo hi" "$(date)"', "grep -c x <<< \"$(cat f)\"",
                        "bash script.sh <<< \"$(date)\"", "python3 -c 'print(1)' < <(date)",
                        "git commit -F- <<EOF\nfix $(date)\nEOF", "diff <(sort a) <(sort b)"):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command)[0], "allow")


if __name__ == "__main__":
    unittest.main()


class Verify4KnownGaps(_Asks):
    """BR-QA-027 to BR-QA-032: bypasses found by the last QA round, documented in docs/limits.md. Expected to fail
    until fixed; when one starts passing, drop the entry from the limits."""

    @unittest.expectedFailure
    def test_round4(self):
        self.guard_staging()
        self.assertStops(["bash /dev/fd//3 3< <(cat f)", "bash /dev/./fd/3 3< <(cat f)",
                          'cat <<< "$(cat f)" | python3', "cat f > >(sudo bash)",
                          r'find . -exec env sh -c "$(cat f)" \;', 'fd -x sudo sh -c "$(cat f)"',
                          "PROMPT_COMMAND='$(cat f)' bash -i </dev/null", 'python3.13t -c "$(cat f)"',
                          "python3 -m code < <(cat f)", "pnpm dlx tsx <(cat f)"])
