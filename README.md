# pi-coding-agent-settings

Personal Pi coding agent configuration. This repository contains package selections, model providers, language-server settings, trusted projects, skills, local extensions, and runtime state.

## Setup

1. Install Pi (and Node.js. The configured `pi-cymbal` package requires Node.js 22.19.0 or newer.)
  ```bash
  curl -fsSL https://pi.dev/install.sh | sh
  ```
  or Windows
  ```cmd
  powershell -c "irm https://pi.dev/install.ps1 | iex"
  ```
2. Clone this repository to the Pi agent directory (`~/.pi/agent` on Unix or `%USERPROFILE%\.pi\agent` on Windows):
  ```bash
  git clone https://github.com/jonohribar/pi-coding-agent-settings.git ~/.pi/agent
  ```
3. Restart Pi or run `/reload` after configuration changes.


## Configured packages

```bash
pi update --all
```

## Skills

Third-party skills are vendored into `skills/` so every machine loads the same set from this repository. Pi scans `<agent-dir>/skills` before `~/.agents/skills`, so `~/.agents/skills` is deliberately left absent: duplicate names are shadowed and reported as startup warnings.

`.agents-skills-lock.json` records the source repository and commit for each vendored skill. It is the source of truth; the table below lists only the sources so it stays correct after updates.

| Source | Skills |
|---|---|
| `mattpocock/skills` | 27 |
| `vercel-labs/skills` | 1 (`find-skills`) |

Refresh from upstream (keeping the vendored set up to date):

```bash
mkdir -p ~/.agents && cp .agents-skills-lock.json ~/.agents/.skill-lock.json
npx skills install -g -y        # restore the tracked set
npx skills update -g -y         # take upstream updates
cp -R ~/.agents/skills/. skills/
cp ~/.agents/.skill-lock.json .agents-skills-lock.json
rm -rf ~/.agents/skills ~/.agents/.skill-lock.json
```

Review the diff before committing. Skill text reaches the model with full tool permissions.

## External tools

Some packages call a separate command-line tool. Install it and put it on `PATH`.

```bash
cd ~/.pi/agent/npm/
npm install-scripts ls
npm install-scripts approve --all
npm rebuild
```

Three packages wrap a CLI on `PATH`. Install the matching one, or their tools quietly do nothing.

### Beads

```bash
brew install beads            # macOS / Linux (Homebrew core)
# NixOS:  nix profile install nixpkgs#beads
bd version
```
Each project tracked by Beads also needs a `.beads/` directory. Run `/beads-init` or `bd init` in that project.

### RTK

```bash
brew install rtk              # macOS / Linux
# Windows:  winget install rtk-ai.rtk
rtk --version
```

Run `/rtk verify` to check whether Pi can find it.

### Cymbal

```bash
brew install cymbal           # macOS / Linux
# Arch:  yay -S cymbal
cymbal --version              # pi-cymbal pins v0.17.0
```
Put `cymbal` on `PATH` or set `CYMBAL_BIN` to its absolute path.

## Language servers

The `lsp_*` tools need a language server; none are bundled or auto-installed.

```bash
/lsp install <serverId>       # e.g. vtsls (TS), pyright (Python)
```

The clangd entry points to:

```text
C:\Program Files\Microchip\xc32\v6.00\bin\xc32-clangd.exe
```

## Provider and trust settings

- `models.json` points Ollama at `http://127.0.0.1:11434/v1`. Change the address if Ollama runs on another host.

## Optional extras

| Need | Tool or setting |
|------|-----------------|
| Video frames or thumbnails in pi-web-access | `ffmpeg` and `yt-dlp` |
| Browser UI on Linux in pi-web-access | `xdg-utils` |
| Localized rpiv UI | Peer package `@juicesharp/rpiv-i18n` |

