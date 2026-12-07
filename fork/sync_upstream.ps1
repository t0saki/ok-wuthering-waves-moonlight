# Merge an upstream ok-wuthering-waves release into the current fork branch.
#   .\fork\sync_upstream.ps1            # latest upstream v* tag
#   .\fork\sync_upstream.ps1 v3.8.22    # a specific tag
# Steps: fetch -> move master to the tag -> merge the tag into the current branch
# (rerere replays conflict resolutions made before) -> sync ok-script -> safe tests.
# Nothing is pushed. Rerun the same command after resolving conflicts by hand.
param([string]$Tag)
$ErrorActionPreference = 'Stop'

function Invoke-Git {
    & git @args
    if ($LASTEXITCODE -ne 0) { throw "git $($args -join ' ') failed ($LASTEXITCODE)" }
}

Set-Location (git rev-parse --show-toplevel)
$py = '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { $py = 'python' }

if (git status --porcelain --untracked-files=no) {
    Write-Host 'Working tree has uncommitted changes; commit or stash them first.' -ForegroundColor Red
    exit 1
}
Invoke-Git config rerere.enabled true
Invoke-Git config rerere.autoupdate true

Invoke-Git fetch upstream --tags --quiet
if (-not $Tag) { $Tag = git tag -l 'v*' --sort=-v:refname | Select-Object -First 1 }
$branch = git rev-parse --abbrev-ref HEAD
Write-Host "== upstream $Tag -> $branch" -ForegroundColor Cyan

$changedTests = @()
git merge-base --is-ancestor $Tag HEAD
if ($LASTEXITCODE -eq 0) {
    Write-Host "$branch already contains $Tag; only syncing ok-script and running the checks."
} else {
    # master mirrors upstream exactly
    git merge-base --is-ancestor master $Tag
    if ($LASTEXITCODE -eq 0) { Invoke-Git branch -f master $Tag }
    else { Write-Host "warning: master has commits that are not in $Tag; master left as is" -ForegroundColor Yellow }

    $changedTests = @(git diff --name-only "HEAD...$Tag" -- 'tests/Test*.py')

    git merge --no-edit $Tag -m "Merge upstream $Tag into $branch"
    if ($LASTEXITCODE -ne 0) {
        $unresolved = @(git diff --name-only --diff-filter=U)
        if ($unresolved.Count -eq 0) {
            Invoke-Git commit --no-edit   # rerere resolved every conflict
        } else {
            Write-Host "`n== conflicts left (rerere could not resolve):" -ForegroundColor Red
            $unresolved | ForEach-Object { Write-Host "  $_" }
            Write-Host "Resolve them, run 'git commit', then rerun: .\fork\sync_upstream.ps1 $Tag"
            exit 2
        }
    }
}

$oks = Select-String -Path pyproject.toml -Pattern 'ok-script\[[^\]]*\]==[0-9.]+' |
    Select-Object -First 1 | ForEach-Object { $_.Matches[0].Value }
if ($oks) {
    & uv pip install --python $py $oks   # no-op when already installed
    if ($LASTEXITCODE -ne 0) { throw "uv pip install $oks failed" }
}

# fork suites + upstream tests that changed in this release; run_tests_safe restores configs/
$forkTests = @('tests/TestCustomCharLoader.py', 'tests/TestCustomTeamGuard.py', 'tests/TestCustomTeamSmoke.py',
    'tests/TestCloudDetections.py', 'tests/TestCharacterCodeTab.py', 'tests/TestBaseCombatTask.py')
$tests = @($forkTests + $changedTests | Sort-Object -Unique | Where-Object { Test-Path $_ })
Write-Host "== tests: $($tests -join ' ')" -ForegroundColor Cyan
& $py working/custom_team_tools/run_tests_safe.py @tests
$testExit = $LASTEXITCODE

Select-String -Path 'configs/Game Hotkey.json' -Pattern '"(Echo|Liberation) Key"' | ForEach-Object { $_.Line.Trim() }
if ($testExit -ne 0) { Write-Host '== tests FAILED, see above' -ForegroundColor Red; exit $testExit }
Write-Host "== done. Push when ready: git push origin $branch" -ForegroundColor Green
