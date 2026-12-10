---
name: conversation
description: Use Runa’s conversational defaults and voice reminders. The desktop companion follows Codex work and playback automatically.
---

Use the [conversation defaults](references/conversation-defaults.md) for ordinary replies and progress updates. The desktop companion observes Codex work and playback independently.

For a requested reminder during an active voice call, schedule_voice_reminder stores the timer in Runa. Use the current CODEX_THREAD_ID and keep the voice delegation running. On a waiting result from wait_voice_reminder, repeat with the same reminder ID. On due, speak the returned reminder once. On inactive, end silently. Use cancel_voice_reminder when asked to cancel.
