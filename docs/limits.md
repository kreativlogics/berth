# What berth does not do

berth checks the commands Claude Code runs on your machine. It is a guard against an agent (or a tired person
approving it) deploying over someone else's work, not a security boundary against a hostile user.

## Known misses

The main ones have a test marked as an expected failure (in `tests/test_hook.py` and `tests/test_qa_round1.py`),
so a future fix shows up.

- **A deploy through a script the agent writes first.** `printf 'make deploy-staging' > go.sh && bash go.sh`: the
  hook sees the command, not what the file will contain when it runs. Patterns for your own deploy scripts
  (`deploy-staging.sh`, `bin/deploy staging`) still match by name.
- **A link made in the same command, then followed by `..`.** `ln -s .git/refs l && echo x > l/../config`: the link
  does not exist yet when berth checks, so `l/..` reads as the project folder. Once a link exists, a later command
  or file edit through `link/..` is read where the system goes.
- **Aliases and shell functions.** A profile alias `dstg` that runs a deploy looks like an unknown command. Add a
  pattern for it if you use one.
- **Commands built at run time.** `eval "$CMD"`, variables holding the program name, or a deploy started by another
  program's config (a git hook, a task runner reading its own file) are outside what a command-line check can see.
  So are programs that run commands from their own language: `awk 'BEGIN{system("...")}'`, `make -f` on a file
  written first, or a git alias set with `git -c alias.x=...`. File name patterns are expanded against the files
  that exist when berth checks, so a file the same command creates first (`touch x && make deploy-st*`) is not
  seen; a push of a branch given as a pattern asks either way.
- **Environment names held in a variable or loop of the same command.** `X=staging; make deploy-$X`,
  `for env in staging; do make deploy-$env; done`, or a name read with `read` or `printf -v` is not seen: berth
  reads words as written and does not run the shell's assignments. A pattern that matches the program alone
  (`^make deploy-`) catches these, at the cost of matching every environment.
- **Claude Code's PowerShell tool.** The hook checks Bash and the file tools. Where Claude Code offers a PowerShell
  tool, its commands are not checked. Windows is not supported in 0.2.
- **CI that deploys on an ordinary push.** If pushing to `release/staging` deploys, berth does not know that unless
  you add a pattern for the push (`^git push\b.*\brelease/staging\b`).
- **Other machines and other tools.** A teammate without berth, a person clicking a deploy button, or a CI job only
  sees the lock if it checks lock branches. branch-deploy does; other tools need their own check.
- **A copy of berth's CLI under another name.** `cp berth.py b.py && python3 b.py takeover ...` is not recognised as
  berth's own tool. Given berth's data folder on the command line it asks, as any unknown program does; a copy edited
  to name the folder inside itself does not. `takeover` still refuses anything but a stale lock and needs the
  lock's exact ref.
- **Whole-tree git commands and branch switches.** `git checkout .`, `git rm -r .`, `git clean` and switching to a
  branch with another `.berth/config.json` change the project file without naming it. Only the file itself, or a
  folder inside `.berth`, is protected by name. Your own config still applies, and a project file can only tighten
  it.
- **Inline programs that build paths.** `python3 -c` or `node -e` code that names `.berth`, `held.json` or a lock
  branch is denied, but code that builds those names from pieces is the same as a script written then run.
- **Branch names computed from nothing visible.** A push to a branch whose whole name is computed when it runs
  (`git push origin HEAD:"$(decode name)"`) asks only when it deletes or forces, or when the command mentions
  "lock". An ordinary push of `"$(git branch --show-current)"` is left alone, so a name produced entirely by
  another program is not seen.
- **The remote's address changed outside the project.** `git remote set-url`, `git config remote.*`/`url.*` and
  edits to the project's `.git/config` ask or are denied, but a `url.*.insteadOf` rule in your global git config
  (`~/.gitconfig`, `GIT_CONFIG_GLOBAL`) changes where `origin` points without touching the project.
- **Case-insensitive folders on Linux.** Paths are compared ignoring letter case on macOS and Windows only. A
  case-insensitive mount on Linux (some network or FAT volumes) holding berth's data could be reached by a path in
  another case.
- **Subagents.** Their tool calls go through the same PreToolUse hook, but the Stop reminder fires only for the main
  agent (subagents raise SubagentStop, which berth does not use).
- **Programs that run other programs.** berth unwraps the common wrappers and reads what shells, `env -S`,
  `find -exec` and `script` run. A push to a lock branch through any other program (`setsid`, `osascript`, `jj`)
  is denied only when that program's own words name the lock branch; a deploy started by such a program, or a program that
  writes berth's files without naming them, is not seen. `env -S` is split as env splits it; a split string
  with `${VAR}`, an unclosed quote or an unknown escape is asked about (denied when nobody is there), since the
  program it runs is not known.

## Design limits

- **A local remote reached only by pattern.** When the lock store's remote is a folder on this machine, a `find`
  run from a folder above it whose tests match the lock only by a loose name (`find .. -name 'staging*' -delete`),
  or a program berth does not know deleting files there, is not seen. Remotes on a server are not reachable this way.

- **Identity is a name, not proof.** `created_by` is your configured identity, else the git `user.name` (or OS
  login) berth first saw, kept in `identity.json` so a later `git config user.name` does not change it. The first
  SessionStart or tool call after install keeps it, guarded or not, so a rename in another project cannot carry
  over. A rename made before berth was installed is kept as your name. If you
  change your name on purpose, set `identity`; SessionStart tells you when the two differ. Anyone with push access
  to the remote can write a lock with any name; berth only prevents the agent from doing it through berth or raw
  git. Use branch protection on `*-branch-deploy-lock` if you need more.
- **Clocks.** End times are compared with this machine's clock in UTC. A machine whose clock is hours off sees claims
  end early or late.
- **No automatic release at session end.** SessionEnd cannot wait for the network, so berth records claims still
  held and reports them at the next SessionStart instead. The claim's end time is the backstop.
- **branch-deploy locks never expire.** berth treats them as held until `stale_after_hours`, then offers `takeover`;
  it never removes them on its own.
- **Cost of a deploy check.** Each deploy command reads the remote once (`ls-remote`, plus a `fetch` for each lock
  that exists). On a slow or unreachable remote each git call waits up to 20 seconds and all of them together up
  to 45, then `fail_mode` decides, inside the hook's 60-second timeout.
- **Generic matching is word-based.** With `generic_patterns` on, a command whose program or first two plain
  arguments contain a deploy word, and that names a guarded environment anywhere, counts as a deploy. For a shell
  or interpreter running a script (`bash scripts/deploy.sh staging`, `uv run deploy.py staging`) the script's name
  stands in for the program. Other paths and file names do not count as the deploy word, but option values do (skipping them would also skip
  `make -k deploy-staging`), so `docker build -t app:release --build-arg ENV=staging .` or
  `gh release create v1 --notes "staging fixes"` are treated as staging deploys. Approve them when asked, or turn
  `generic_patterns` off and list your deploy commands as patterns.
- **Scripts made when the command runs ask.** While an environment is guarded, a shell, `source`, `eval` or an
  interpreter given a script from `$(...)`, `<(...)`, zsh's `=(...)` or backticks asks. berth looks for it as the
  script file (also `/dev/fd/N`), the `-c`/`-e` code, an option value, a start-up file (`BASH_ENV`, `--rcfile`),
  stdin (a redirect, here-string or heredoc, also passed on by `cat` or `tee` into a pipe, or into a `-c` script),
  `>(bash)`, a program run by `find -exec`, `fd -x`, `xargs` or a launcher (`uv run`, `npx tsx`), and a module that
  runs a script (`python3 -m pdb`). It is refused when nobody is there to confirm, because berth cannot see what it
  will run. That includes everyday ones such as `source <(kubectl completion bash)` or `eval "$(direnv export
  bash)"`; approve them when asked. This is a check against mistakes, not a sandbox: inline code that reads its
  arguments or stdin is recognised by common names only (`sys.argv`, `ARGV`, `shift`, `stdin`, `input(`), and
  interpreters berth does not know (`awk` programs, `Rscript`, `julia`, `expect`) are not covered.
- **Code bash runs from variables.** `PS0`, `PS1`, `PS2`, `PS4`, `PROMPT_COMMAND` and exported functions
  (`BASH_FUNC_name%%`) set on a shell's command line are read as commands. Ones set earlier in the session or in
  a start-up file are not.
- **zsh spellings.** `=prog` and the `-` precommand modifier are read as the program they run.
- **Your git hooks run on berth's pushes.** Claims are pushed with plain `git push`, so a `pre-push` hook runs for
  them too. A hook that is slow counts toward the 20-second limit; one that refuses the lock branch makes the claim
  fail with its message.
- **Long commands.** berth reads the first 20,000 characters of a command. A longer command, while any
  environment is guarded, goes to `fail_mode` (ask by default) rather than being checked in part.
- **Regex patterns from a project file.** A project can add patterns. Patterns with the shapes that backtrack
  exponentially (a repeat, `?` or `|` inside a repeat) are refused, and commands are capped at 20,000 characters.
  If a pattern still made the hook run past its 60-second timeout, Claude Code blocks the call (`onFailure:
  "block"`, Claude Code 2.1.295 or later; older versions let it go ahead unchecked). Keep patterns simple.
- **A hook that cannot run.** With `onFailure: "block"`, a missing or broken `python3` blocks Bash and file edits
  until you fix it or disable the plugin (`/plugin disable berth@berth`). Before Claude Code 2.1.295 such a hook
  does not decide, and the call goes ahead; `/berth:config doctor` warns about an older version.
- **Run-time scripts, known gaps (BR-QA-027 to BR-QA-032).** The checks for text that is made and then run are
  best-effort. These spellings are not seen and are allowed:
  - a `/dev/fd` path written with extra slashes or `.` parts, or a descriptor opened by an earlier `exec`;
  - text piped into an interpreter (`cat <<< "$(cat f)" | python3`), or sent through `>(sudo bash)`;
  - `find -exec` or `fd -x` through `env`, `sudo` or `nice` running `-c "$(...)"`;
  - a command substitution in `PROMPT_COMMAND` that runs as a command;
  - free-threaded interpreter names such as `python3.13t`;
  - `python3 -m code` and `pnpm dlx` (`pnpx` is read).
  Deploy patterns still see through the wrappers; only the check for scripts made at run time misses these.
- **Not supported in 0.2:** the GitHub deployments API as a store, a server store, claims for other people, queues,
  calendar holds, Windows.
