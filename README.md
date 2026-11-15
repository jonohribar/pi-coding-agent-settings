# pi-coding-agent-settings

Personal Pi coding agent configuration: the `settings.json` package list, agent instructions, and per-extension config used on every Pi machine. This README captures every extension the config depends on and every external binary one of them calls, so a new machine comes up complete instead of silently missing a tool.

## Setup

```bash
git clone https://github.com/jonohribar/pi-coding-agent-settings.git ~/.pi/agent
```

The repo's `settings.json` already lists the extension packages. Make sure they are installed, then add the binaries the wrapped packages call on `PATH`. Restart Pi (or `/reload`) afterwards.

### 1. Packages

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

### 2. Binaries

Three packages wrap a CLI on `PATH`. Install the matching one, or their tools quietly do nothing.

**beads** needs `bd`:

```bash
brew install beads            # macOS / Linux (Homebrew core)
# NixOS:  nix profile install nixpkgs#beads
bd version
```

Each repo you track tasks in also needs a `.beads/` directory. Run `/beads-init` in it (or `bd init`). Until that exists the `beads_*` tools refuse.

**rtk-optimizer** needs `rtk`:

```bash
brew install rtk              # macOS / Linux
# Windows:  winget install rtk-ai.rtk
rtk --version
```

`pi-rtk-optimizer` calls `rtk rewrite` ([rtk-ai/rtk](https://github.com/rtk-ai/rtk)). Without it, commands run unchanged and output compaction still works; only the rewrite feature needs `rtk`. Check with `/rtk verify`.

**cymbal** needs `cymbal`:

```bash
brew install cymbal           # macOS / Linux
# Arch:  yay -S cymbal
cymbal --version              # pi-cymbal pins v0.17.0
```

`pi-cymbal` maps the `cymbal_*` tools to the [cymbal CLI](https://github.com/1broseidon/cymbal). It must be on `PATH`, or set `CYMBAL_BIN` to its absolute path.

### 3. Language servers

The `lsp_*` tools need a language server; none is bundled or auto-installed.

```bash
/lsp install <serverId>       # e.g. vtsls (TS), pyright (Python)
```

Supported: vtsls, pyright, yamlls, jsonls (npm), gopls (go), rust-analyzer / jdtls (GitHub release).

### 4. Optional extras

| Need | Add |
| --- | --- |
| Video frames / thumbnails (pi-web-access) | `brew install ffmpeg yt-dlp` |
| Curator UI in browser on Linux (pi-web-access) | `xdg-utils` (`apt`/`dnf`/`pacman`) |
| Localized rpiv UI | peer `@juicesharp/rpiv-i18n` |
| Full icon set (open-tui / atelier) | a Nerd Font |
| Notification sound (pi-notify) | `PI_NOTIFY_SOUND_CMD` |
| tmux notifications (pi-notify) | `set -g allow-passthrough on` |