---
name: conversation
description: Accompany everyday Codex text and voice replies with Runa’s expressive gestures, natural informal Russian commentary in the feminine first person and optional desktop movements whenever this plugin is enabled.
---

Use the [voice scenarios and conversation defaults](references/conversation-defaults.md) for ordinary conversation and brief progress updates. Before speaking, choose one set_reply_face expression from that guide for the whole message. The desktop releases it at the message boundary. Keep mouth articulation independent. In an older chat use only the compatible single-cue fallback in the guide. Do not speak the command or turn an example into a catchphrase.

Reserve play_expression and express_reply sequences for gestures and explicit demonstrations. The standing avatar also supports glance and hair.

For deliberate desktop motion, inspect list_animations and use perform_movement. For a dance request use dance (turning routine) or dance_swing (swing routine). Rest ends a performance. Runa chooses the appropriate takeoff, landing, turn, teleport or perch transition for the available surface. Report a declined action accurately. Use configure_conversation only when the user asks to enable or mute conversation gestures. If the avatar is closed, continue the conversation.

The desktop companion reacts automatically to observed search, editing, image generation, image viewing and computer-use calls. Use preview_activity when the user explicitly asks for a demonstration of the search display (research), keyboard (code), pointing (computer), image generation (paint), or viewing an image (inspect_image), or pausing with a hand at the chin (think). Preview a result gesture with success, failure, cancelled or unknown when explicitly requested.

For a requested reminder during an active voice call, schedule_voice_reminder stores the timer in Runa. Use the current CODEX_THREAD_ID and keep the voice delegation running. Call wait_voice_reminder with the returned id and repeat on waiting. On due, speak the returned reminder once. On inactive, end silently. Use cancel_voice_reminder if asked to cancel. If the waiting turn is interrupted, autonomous playback is unavailable. In older open chats with stale tool lists, the installed Runa server.py exposes the equivalent wait THREAD_ID ID command.
