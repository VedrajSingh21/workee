# Workee Installation & Setup Guide

**Workee** (with backward-compatible aliases `repomind` and `task-factory`, package `coding-task-factory`) is a unified developer tool for repository intelligence, AST code analysis, feature opportunity discovery, specification and reference solution synthesis, and multi-gate benchmark quality validation.

Primary executable: `workee`
Backward-compatible aliases: `repomind`, `task-factory`

---

## 1. System Requirements

- **Operating System:** Windows 10/11 (64-bit), macOS 12+ (Apple Silicon or Intel), or Linux (Ubuntu 22.04+, Debian 12+, Fedora 38+, Arch)
- **Python Version:** Python 3.12 or newer
- **Git:** Git 2.30+ installed and available on system PATH
- **Recommended Package Manager:** [`pipx`](https://pypa.github.io/pipx/) (for globally isolated command installation)

---

## 2. Installation via pipx (Recommended for Global CLI Access)

`pipx` installs Workee into an isolated environment and exposes the `workee`, `repomind`, and `task-factory` commands globally on your terminal PATH without modifying system packages.

### Step 2.1: Install pipx (if not already installed)

#### Windows (PowerShell / Windows Terminal):
```powershell
# Using Python
py -3.12 -m pip install --user pipx
py -3.12 -m pipx ensurepath

# Or using winget / scoop
winget install pipx
pipx ensurepath
```
*Note:* After running `pipx ensurepath`, close and reopen your PowerShell or Windows Terminal window to apply PATH updates.

#### macOS (Homebrew):
```bash
brew install pipx
pipx ensurepath
```
*Note:* Restart your terminal or run `source ~/.zshrc`.

#### Linux (Debian / Ubuntu):
```bash
sudo apt update
sudo apt install pipx
pipx ensurepath
```
*Note:* Restart your terminal or run `source ~/.bashrc`.

---

### Step 2.2: Install Workee from Source Repository

Because the repository is currently private (or before public PyPI release), install directly from the cloned repository or repository URL:

```bash
# 1. Clone the repository
git clone https://github.com/VedrajSingh21/workee.git
cd workee

# 2. Install globally via pipx
pipx install .

# 3. Optional: Install with Gemini AI support
pipx install .[agent]
```

Verify that the commands are accessible globally:
```bash
workee --version
# Output: workee 0.1.0 (or repomind 0.1.0 / task-factory 0.1.0)

repomind --version
task-factory --version
```

---

## 3. Development Installation (Editable Mode)

For contributing or running test harnesses:

```bash
# Clone and enter directory
git clone https://github.com/VedrajSingh21/workee.git
cd workee

# Create virtual environment (Python 3.12+)
python -m venv .venv

# Activate virtual environment
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

# Install in editable mode (with development and test tooling)
python -m pip install -e ".[dev]"

# Optional: Install with Gemini AI support
python -m pip install -e ".[agent,dev]"
```

---

## 4. Package Publication Notice & Distinction

> [!IMPORTANT]
> **Repository Privacy & PyPI Publication Distinction:**
> The repository `VedrajSingh21/workee` is currently **private**.
> The public command `pipx install workee` from the PyPI index will **not** work until the package is officially published to PyPI.
> Users and evaluators must install from the cloned source directory (`pipx install .`) as shown above.

### Future PyPI Publication Requirements:
1. Register project name `repomind` (or `coding-task-factory`) on PyPI.
2. Build verified sdist and wheel: `python -m build` or `uv build`.
3. Check distribution with `twine check dist/*`.
4. Upload artifacts using trusted GitHub Actions or PyPI API tokens: `twine upload dist/*`.

---

## 5. First-Run & Verification

### 1. View Help and Available Commands
```bash
workee --help
workee help
```

### 2. Start Interactive Conversational Mode
```bash
workee
# Or:
workee chat
```

### 3. Run Direct Factory Commands
```bash
# Show configuration
workee config show

# Validate configuration integrity
workee config validate

# List packaged benchmark tasks
workee tasks list
```

---

## 6. Updating or Uninstalling Workee

### To update:
```bash
cd workee
git pull origin main
pipx install --force .
```

### To uninstall:
```bash
pipx uninstall coding-task-factory
```
