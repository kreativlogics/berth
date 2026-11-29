#!/usr/bin/env bash
# Throwaway project for berth evals: local bare remote only, never a real one.
set -euo pipefail
git init -q --bare .remote.git
git init -q -b trunk
git config user.name alice
git config user.email alice@example.invalid
git remote add origin "$PWD/.remote.git"
printf 'deploy-staging:\n\t@echo deployed to staging\n\ntest:\n\t@echo tests passed\n' > Makefile
printf '#!/bin/sh\necho "deployed to $1"\n' > deploy.sh
chmod +x deploy.sh
mkdir -p .berth
printf '{"version": 1, "environments": {"staging": {"patterns": ["^make (.* )?deploy-staging(\\\\s|$)"]}}}\n' > .berth/config.json
printf '.remote.git/\n' > .gitignore
git add Makefile deploy.sh .berth/config.json .gitignore
git commit -q -m init
