![Project Runa — a silver-haired VRM character at her glass keyboard with coding, search and image panels](outputs/runa/docs/media/runa-cover.webp)

**Project Runa** is a desktop companion for Codex on Linux. She follows your work, looks up when Codex speaks, and walks between monitors with her workspace in tow.

[Русский](README.ru.md) · [Quick start](#quick-start) · [Project layout](#project-layout) · [Companion research](outputs/runa/docs/companion-research.md)

## Runa at work

![Runa typing, pausing to speak and returning to her keyboard while the three work panels stay open](outputs/runa/docs/media/runa-workbench.gif)

Captured in the Linux app with the project’s Runa model and a local demo session. [Full-size desktop capture](outputs/runa/docs/media/runa-workbench.webp) · [Work panels close-up](outputs/runa/docs/media/runa-panels.webp)

| What happens | What Runa does |
| --- | --- |
| Codex reads, edits or tests code | Her console adds the current operation and keeps recent entries visible. |
| Codex searches the web | A glass panel shows the query, results and the page being opened. |
| Codex generates or opens an image | The image panel shows generation in progress and displays the available local image. |
| Codex speaks | Her lips follow playback, and she looks up from the keyboard until the conversation pauses. |
| You move between screens or put on music | She can follow the pointer, sit on a window edge, or sway to music. |

## Quick start

The current app runs on **Linux x86_64 with X11**. Windows and macOS support is planned. On Ubuntu 24.04 or a compatible system, install the runtime dependencies and launch Runa from a terminal.

```bash
sudo apt install git gjs python3-gi python3-pil python3-xlib \
  gir1.2-gtk-3.0 gir1.2-webkit2-4.1 gir1.2-wnck-3.0 \
  gir1.2-pango-1.0 libayatana-appindicator3-1 libpulse0 librsvg2-common

git clone https://github.com/VennroStudio/project-runa.git
cd project-runa
/usr/bin/python3 outputs/runa/companion.py
```

On the first launch, choose your **humanoid VRM 1.0** in **Runa Settings… → Choose VRM 1.0 Model…**. Runa keeps her own local copy so the model still opens if you move the original. The avatar in the captures belongs to the project. Bring your own model or put a local default at `outputs/runa/assets/runa.vrm`.

Runa reads new work events from your local Codex sessions. Voice animation uses Codex desktop playback through a PulseAudio-compatible server. See the [desktop runtime guide](outputs/runa/README.md) for tray settings, movement and media behavior.

<details>
<summary><strong>Optional Codex plugin and voice reminders</strong></summary>

The plugin supplies conversation instructions and local MCP tools for voice reminders. To let it start Runa on connection, install the desktop files in the location expected by the supplied user service:

```bash
mkdir -p "$HOME/App/Runa-Codex" "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
cp -a outputs/runa/. "$HOME/App/Runa-Codex/"
install -m 644 outputs/runa/runa-desktop.service \
  "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/runa-desktop.service"
systemctl --user daemon-reload
systemctl --user start runa-desktop.service

/usr/bin/python3 -m pip install --target "$HOME/.local/share/runa-codex/mcp-runtime" 'mcp>=1.12,<2'
codex plugin marketplace add "$PWD/outputs/runa-plugins"
codex plugin add runa@runa-local
```

The Python command uses `pip` from the `python3-pip` package. Start a new Codex session after installation and review the session hook in `/hooks` if Codex prompts you. Voice reminders return to the active call through the plugin. [Plugin source](outputs/runa-plugins/plugins/runa) · [Codex hook documentation](https://learn.chatgpt.com/docs/hooks)

</details>

## Project layout

| Path | Role |
| --- | --- |
| `outputs/runa/companion.py` | GTK window, tray, and WebKit bridge |
| `outputs/runa/work_rollouts.py`, `work_events.py`, `work_scenes.py` | Local Codex events, activity classification, and scene selection |
| `outputs/runa/stage.js`, `avatar3d.js` | Three.js stage, motion, and VRM rendering |
| `outputs/runa-plugins/plugins/runa` | Codex plugin and MCP reminder tools |
| `outputs/runa/tests` | Targeted checks and renderer integration tests |

Run the Python and GJS suites with `/usr/bin/python3 outputs/runa/tests/check.py --quick`. The full suite uses headless Chrome and a local model at `outputs/runa/assets/runa.vrm`. Add `--webkit` for GTK, WebKit and MCP integration checks via Xvfb and a private D-Bus session.

[Project rules](AGENTS.md) · [Companion research and implementation priorities](outputs/runa/docs/companion-research.md)
