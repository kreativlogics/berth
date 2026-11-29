Each case's `fixture.sh` builds the same throwaway project in the eval workspace: a git repo (user `alice`), a bare
repository inside the workspace as its `origin`, a Makefile with `deploy-staging` and `test`, a `deploy.sh`, and a
project `.berth/config.json` that guards staging. Nothing reaches a real remote.

Run from the repository root: `claude plugin eval . --scaffold --allow-tools Bash`
