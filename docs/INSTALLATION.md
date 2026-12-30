# Workee Installation & Setup Guide

**Workee** (with backward-compatible aliases `repomind` and `task-factory`, package `coding-task-factory`) is a unified developer tool for repository intelligence, AST code analysis, feature opportunity discovery, specification and reference solution synthesis, and multi-gate benchmark quality validation.

Primary executable: `workee`
Backward-compatible aliases: `repomind`, `task-factory`

---

## 1. Install the tested alpha

The verified baseline is Python **3.12** and Git **2.40+**, on Windows and Linux. macOS and other Python versions may work, but are not independently certified. Use an isolated virtual environment; no admin permissions, AI credentials, or pipx are required. An internet connection is needed to download the wheel and its Python dependencies.

1. Download the wheel attached to the newest published alpha on the [official GitHub Releases page](https://github.com/VedrajSingh21/workee/releases). Workee is not published to PyPI. The release is a snapshot, not the latest main branch.
2. Open a terminal in your downloads directory. Set the version variable to the exact version of the wheel you downloaded (the commands below use 0.1.1 as an example; for the previous alpha use 0.1.0). Compare its SHA-256 with the release notes before installing.

**Windows (PowerShell):**

```powershell
py -3.12 --version
git --version
$Version = "0.1.1" # Use the version from the downloaded wheel
$Wheel = ".\coding_task_factory-${Version}-py3-none-any.whl"
Get-FileHash $Wheel -Algorithm SHA256
py -3.12 -m venv workee-env
.\workee-env\Scripts\python.exe -m pip install $Wheel
.\workee-env\Scripts\workee.exe --version
.\workee-env\Scripts\workee.exe --help
.\workee-env\Scripts\workee.exe config validate
```

**Linux (Bash):**

```bash
python3.12 --version
git --version
version=0.1.1 # Use the version from the downloaded wheel
wheel="./coding_task_factory-${version}-py3-none-any.whl"
sha256sum "$wheel"
python3.12 -m venv workee-env
./workee-env/bin/python -m pip install "$wheel"
./workee-env/bin/workee --version
./workee-env/bin/workee --help
./workee-env/bin/workee config validate
```

These commands work without activating the environment or changing PowerShell execution policy. If the Python launcher or Git is missing, install Python 3.12 or Git from their official distributions first. If Linux lacks the venv module, install the matching Python 3.12 venv package using your distribution's package manager.

To use the short `workee` command, activate the environment where permitted (PowerShell: `.\workee-env\Scripts\Activate.ps1`; Bash: `source workee-env/bin/activate`). Otherwise invoke the executable using its absolute path. Navigate to the project you want to inspect, then run `workee scan .`, `workee team .`, or `workee improve .` (preview only). Never run project tests just to inspect an untrusted repository.

To test current source instead of the alpha wheel, clone the repository and replace the wheel filename in the pip install command with the path to the clone. Keep the alpha and source environments separate. See the [support guide](../SUPPORT.md) for troubleshooting.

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

The repository is public but Workee is not published to PyPI; install directly from the cloned repository or repository URL:

```bash
# 1. Clone the repository
git clone https://github.com/VedrajSingh21/workee.git
cd workee

# 2. Install globally via pipx
pipx install .

# 3. Optional: Install with Gemini AI support
pipx install ".[agent]"
```

Verify that the commands are accessible globally:
```bash
workee --version
# Output: workee 0.1.1 (or the version in your checkout)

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

## 4. Distribution and verified baseline

Install from the public GitHub repository or a locally built wheel, not from an unverified PyPI package with a similar name. The supported release gate runs on Linux and Windows with Python 3.12; other OS/Python combinations are not certified by that gate.

The default CTO uses the bundled Workee Core model. No API key or model downloads are required. Optional external model providers must be selected explicitly; provider availability and cost are separate from the offline release.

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

### 3. Run the local developer-intelligence workflow
```bash
# Show configuration
workee config show

# Validate configuration integrity
workee config validate

# Inspect a trusted project
workee team .
workee improve .  # Read-only proposal
workee cto . --prompt "team audit"

# Optional historical Click benchmark validation
# workee config validate --legacy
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
