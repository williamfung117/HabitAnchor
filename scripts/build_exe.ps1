# Build a standalone Windows executable using PyInstaller inside the project workspace.
$ErrorActionPreference = "Stop"

Write-Host "Running unit tests before packaging..." -ForegroundColor Cyan
python -m pytest -v
if ($LASTEXITCODE -ne 0) {
    throw "Tests failed; aborting build."
}

Write-Host "Building HabitAnchor.exe..." -ForegroundColor Cyan
python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --noconsole `
    --name HabitAnchor `
    --collect-all customtkinter `
    --add-data "config.example.json;." `
    main.py

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed."
}

Write-Host "Build succeeded: dist\HabitAnchor.exe" -ForegroundColor Green
