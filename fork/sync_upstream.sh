#!/usr/bin/env bash
# Merge an upstream ok-wuthering-waves release into the current fork branch.
#   bash fork/sync_upstream.sh            # latest upstream v* tag
#   bash fork/sync_upstream.sh v3.8.22    # a specific tag
# Steps: fetch -> move master to the tag -> merge the tag into the current branch
# (rerere replays conflict resolutions made before) -> sync ok-script -> safe tests.
# Nothing is pushed.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
PY=.venv/Scripts/python.exe; [ -x "$PY" ] || PY=.venv/bin/python

if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "Working tree has uncommitted changes; commit or stash them first."; exit 1
fi
git config rerere.enabled true
git config rerere.autoupdate true

git fetch upstream --tags --quiet
TAG="${1:-$(git tag -l 'v*' --sort=-v:refname | head -1)}"
BRANCH="$(git rev-parse --abbrev-ref HEAD)"
echo "== upstream $TAG -> $BRANCH"

CHANGED_TESTS=""
if git merge-base --is-ancestor "$TAG" HEAD; then
  echo "$BRANCH already contains $TAG; only syncing ok-script and running the checks."
else

  # master mirrors upstream exactly
  if git merge-base --is-ancestor master "$TAG"; then
    git branch -f master "$TAG"
  else
    echo "warning: master has commits that are not in $TAG; master left as is"
  fi
  CHANGED_TESTS="$(git diff --name-only HEAD..."$TAG" -- 'tests/Test*.py' | tr '\n' ' ')"

  if ! git merge --no-edit "$TAG" -m "Merge upstream $TAG into $BRANCH"; then
    if [ -z "$(git diff --name-only --diff-filter=U)" ]; then
      git commit --no-edit   # rerere resolved every conflict
    else
      echo; echo "== conflicts left (rerere could not resolve):"
      git diff --name-only --diff-filter=U
      echo "Resolve them, run 'git commit', then: bash fork/sync_upstream.sh $TAG (it reruns the checks)."
      exit 2
    fi
  fi
fi

NEW_OKS="$(grep -oE 'ok-script\[[^]]*\]==[0-9.]+' pyproject.toml | head -1 || true)"
[ -n "$NEW_OKS" ] && uv pip install --python "$PY" "$NEW_OKS"   # no-op when already installed

# fork suites + upstream tests that changed in this release; run_tests_safe restores configs/
FORK_TESTS="tests/TestCustomCharLoader.py tests/TestCustomTeamGuard.py tests/TestCustomTeamSmoke.py \
tests/TestCloudDetections.py tests/TestCharacterCodeTab.py tests/TestBaseCombatTask.py"
TESTS="$(echo $FORK_TESTS $CHANGED_TESTS | tr ' ' '\n' | sort -u | while read -r t; do [ -f "$t" ] && echo "$t"; done | tr '\n' ' ')"
echo "== tests: $TESTS"
"$PY" working/custom_team_tools/run_tests_safe.py $TESTS

grep -E '"(Echo|Liberation) Key"' "configs/Game Hotkey.json" || true
echo "== done. Push when ready: git push origin $BRANCH"
