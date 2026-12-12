# HabitAnchor

A lightweight, privacy-first Windows desktop daily habit reminder inspired by *Atomic Habits* (Law 1: **Make It Obvious**).

## Quick Start (Development)

```powershell
# 1. Create and activate an isolated virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install development & runtime dependencies
pip install -r requirements-dev.txt

# 3. Run the entry point
python main.py
```

## Privacy & Configuration

- `config.example.json` is the public template committed to Git.
- On first run, HabitAnchor copies `config.example.json` to `config.json` (which is excluded by `.gitignore`).
- Customize `paths.state_file_path` in your local `config.json` to point to a cloud-synced folder (such as Google Drive or iCloud Drive) if you want lightweight cross-device status syncing (`< 1 KB`).

## Roadmap (v1.1+)

- Visual settings panel for customizing task labels, URLs, typography, colors, and capsule shape.
- Subtle micro-interaction visual feedback on task completion and state transitions.
- User-customizable multilingual motivational quotes (stored locally via ignored config/quotes files to keep the public repo copyright-safe).

