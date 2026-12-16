# Merge an upstream ok-wuthering-waves release into the current fork branch.
#   .\fork\sync_upstream.ps1            # latest upstream 3-part v* tag
#   .\fork\sync_upstream.ps1 v3.8.31    # a specific tag
# Steps: fetch -> move master to the tag -> merge the tag into the current branch
# (rerere + merge=ours replay conflict resolutions) -> sync ok-script -> invariants -> safe tests.
# Nothing is pushed. Rerun the same command after resolving conflicts by hand.
param([string]$Tag)
$ErrorActionPreference = 'Stop'

$env:__COMPAT_LAYER = 'RunAsInvoker'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:QT_QPA_PLATFORM = 'offscreen'
$env:OK_DISABLE_FILE_LOG = '1'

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
Invoke-Git config core.longpaths true
Invoke-Git config merge.ours.driver true
Invoke-Git config rerere.enabled true
Invoke-Git config rerere.autoupdate true

Invoke-Git fetch upstream --tags --quiet
if (-not $Tag) {
    $Tag = git tag -l 'v*' --sort=-v:refname |
        Where-Object { $_ -match '^v\d+\.\d+\.\d+$' } |
        Select-Object -First 1
}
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

    $changedTests = @(git diff --name-only "HEAD...$Tag" -- 'tests/Test*.py' 'tests/test_*.py')

    git merge --no-commit --no-ff $Tag
    & $py .github/scripts/sync_upstream_ci.py resolve-merge
    $unresolved = @(git diff --name-only --diff-filter=U)
    if ($unresolved.Count -eq 0) {
        $hasMergeHead = (git rev-parse -q --verify MERGE_HEAD 2>$null)
        git diff --cached --quiet
        if ($hasMergeHead -or $LASTEXITCODE -ne 0) {
            Invoke-Git commit -m "Merge upstream $Tag into $branch"
        }
    } else {
        Write-Host "`n== conflicts left (auto-resolver + rerere could not resolve):" -ForegroundColor Red
        $unresolved | ForEach-Object { Write-Host "  $_" }
        Write-Host "Resolve them, run 'git commit', then rerun: .\fork\sync_upstream.ps1 $Tag"
        exit 2
    }
}

$oks = Select-String -Path pyproject.toml -Pattern 'ok-script\[[^\]]*\]==[0-9.]+' |
    Select-Object -First 1 | ForEach-Object { $_.Matches[0].Value }
if ($oks) {
    & uv pip install --python $py $oks   # no-op when already installed
    if ($LASTEXITCODE -ne 0) { throw "uv pip install $oks failed" }
}

& $py .github/scripts/verify_fork_invariants.py
if ($LASTEXITCODE -ne 0) {
    Write-Host '== fork invariant verification FAILED, see above' -ForegroundColor Red
    exit $LASTEXITCODE
}

# fork suites + upstream tests that changed in this release; run_tests_safe restores configs/
$forkTests = @(
    'tests/TestCustomCharLoader.py',
    'tests/TestCustomTeamGuard.py',
    'tests/TestCustomTeamSmoke.py',
    'tests/TestCloudDetections.py',
    'tests/TestCharacterCodeTab.py',
    'tests/TestBaseCombatTask.py',
    'tests/TestDisguise.py',
    'tests/TestUpstreamSync.py',
    'tests/test_generate_release_notes.py'
)
$tests = @($forkTests + $changedTests | Sort-Object -Unique | Where-Object { Test-Path $_ })
Write-Host "== tests: $($tests -join ' ')" -ForegroundColor Cyan
& $py fork/run_tests_safe.py @tests
$testExit = $LASTEXITCODE

if (Test-Path 'configs/Game Hotkey.json') {
    Select-String -Path 'configs/Game Hotkey.json' -Pattern '"(Echo|Liberation) Key"' | ForEach-Object { $_.Line.Trim() }
}
if ($testExit -ne 0) { Write-Host '== tests FAILED, see above' -ForegroundColor Red; exit $testExit }
Write-Host "== done. Push when ready: git push origin $branch" -ForegroundColor Green
