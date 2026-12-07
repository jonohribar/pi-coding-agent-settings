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
pi install npm:pi-cymbal                      # code navigation
pi install npm:pi-lsp-adapter                 # language-server support
pi install npm:pi-web-access                  # web search / fetch
pi install npm:pi-atelier                     # sidebar + status-rail UI
pi install npm:pi-notify                      # notification on agent end
pi install npm:pi-open-tui                    # alternative TUI
pi install npm:pi-subagents                   # subagent delegation
pi install npm:pi-blackhole                   # context compaction (experimental)
pi install npm:@ff-labs/pi-fff                # fast find / grep
pi install npm:@narumitw/pi-plan-mode          # /plan planning mode
pi install npm:@juicesharp/rpiv-ask-user-question   # structured questions
pi install npm:@juicesharp/rpiv-todo           # /todos task tracking
pi install npm:pi-rtk-optimizer                # rtk rewrite + output compaction
pi install npm:@abix5/pi-beads                 # beads_* task tracking
pi install git:github.com/elpapi42/pi-fork     # fork tool for child investigation
```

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

