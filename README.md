# Project Runa

Runa is an animated desktop companion for Codex on Linux. She walks between monitors, sits on windows and reacts to speech and tool activity. Her floating displays show coding, web searches and images as the work happens.

- [Desktop app and runtime notes](outputs/runa/README.md)
- [Codex plugin and MCP server](outputs/runa-plugins/plugins/runa)

The project avatar is named **Runa**. To use your own humanoid VRM 1.0, open **Runa Settings… → Choose VRM 1.0 Model…**. For a local default, place the model at `outputs/runa/assets/runa.vrm`. The app reads the display name from the model's VRM metadata. The personal avatar is stored locally.

## Development

- `companion.py` owns the GTK application, the desktop window and the handoff to WebKit. `roaming.py`, `desktop_geometry.py` and `rectangles.py` solve movement and placement.
- `work_rollouts.py` reads Codex's append-only logs. `work_events.py` interprets records and `work_scenes.py` decides what to show. The renderer reuses work props and the textures on each face of a display.
- `stage.js` dispatches each frame. `avatar3d.js` coordinates gait, posture and cloth, which each own their part of the rig.
- `bridge.py` follows Codex playback. The plugin and the local D-Bus service handle voice reminders independently of the renderer.

Run `/usr/bin/python3 outputs/runa/tests/check.py` for the Python, GJS and headless Chrome checks. Add `--quick` during work on Python or isolated JavaScript logic. Add `--webkit` to check GTK, WebKit and the real MCP connection on a private X display using `xvfb-run` and `dbus-run-session`. The two renderer checks need a local VRM at the default path. The WebKit check also uses the plugin's local Python dependencies.

See [the project rules](AGENTS.md) for reuse, source verification and testing requirements.
