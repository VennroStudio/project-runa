# Project Runa

Runa is an animated desktop companion for Codex on Linux. She walks between monitors, sits on windows and reacts to speech and tool activity. Her floating displays show coding, web searches and images as the work happens.

- [Desktop app and runtime notes](outputs/runa/README.md)
- [Codex plugin and MCP server](outputs/runa-plugins/plugins/runa)

The project avatar is named **Runa**. To use your own humanoid VRM 1.0, open **Runa Settings… → Choose VRM 1.0 Model…**. For a local default, place the model at `outputs/runa/assets/runa.vrm`. The app reads the display name from the model's VRM metadata. The personal avatar is stored locally.

Run the Python tests from the repository root with `/usr/bin/python3 -m unittest discover -s outputs/runa/tests`.
