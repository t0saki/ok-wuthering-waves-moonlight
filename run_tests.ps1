$env:__COMPAT_LAYER = 'RunAsInvoker'
$env:PYTHONDONTWRITEBYTECODE = '1'
if (-not $env:QT_QPA_PLATFORM) { $env:QT_QPA_PLATFORM = 'offscreen' }
if (-not $env:OK_DISABLE_FILE_LOG) { $env:OK_DISABLE_FILE_LOG = '1' }

$Python = if (Test-Path ".\.venv\Scripts\python.exe") {
  ".\.venv\Scripts\python.exe"
} elseif (Test-Path ".\.venv\bin\python") {
  ".\.venv\bin\python"
} else {
  "python"
}

Get-ChildItem -Path ".\tests\*.py" | Where-Object { $_.Name -cmatch '^(Test|test_).*\.py$' } | ForEach-Object {
  Write-Host "Running tests in $($_.FullName)"
  try {
      & $Python -u run_test.py $_.FullName

      # Check if the previous command succeeded
      if ($LASTEXITCODE -ne 0) {
          throw "Tests failed in $($_.FullName)"
      }
  } catch {
      # Stop the loop and return the error
      Write-Error $_
      exit 1
  }
}
