Write-Host "Running Ruff..."
python -m ruff check .

Write-Host "Checking format..."
python -m ruff format --check .

Write-Host "Running tests..."
pytest

Write-Host "Running pre-commit..."
python -m pre_commit run --all-files

Write-Host "Project check complete."
