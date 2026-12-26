# Appearance and accessibility

In chat, use **Attach files** as a keyboard alternative to dragging files. The [comparison table](MULTI_DOCUMENT.md) has row and column headings, a focusable scroll area and written conflict labels.

Open **Appearance** in the workspace or admin header. Changes preview immediately. Save to keep them, or press Escape to cancel. Reset previews the defaults. Save the preview to apply it.

| Control | What it changes |
| --- | --- |
| Theme | Follow your device or choose Light or Dark. If chat cards stay a different color, set **Answer background** to **Follow theme** in My profile. |
| Interface text | Choose 100%, 112.5% or 125%. Browser zoom and the separate chat text size still work. |
| Contrast | Follow device contrast or choose High contrast for stronger borders and underlined links. |
| Motion | Follow device preferences or reduce motion. Device reduced motion stays in effect. |
| Chat layout | Comfortable uses regular spacing. Compact fits more messages. Wide gives tables extra room on large screens. |
| Workspace shortcuts | Switch off the extra key combinations below if they conflict with assistive technology. |

## Navigate by keyboard

Use Tab to reach **Skip to main content**, then Enter to bypass the header. Shift + Tab moves back. Use Enter or Space to activate buttons. Escape dismisses the appearance dialog without saving.

| Workspace shortcut | Action |
| --- | --- |
| Alt + Shift + A | Open Appearance |
| Alt + Shift + C | Open chat |
| Alt + Shift + F | Reveal and focus saved chat search when signed in with history available |
| Escape in chat | Stop an active answer |

On a small screen, use **Saved chats** to hide or reveal the list. Search also reveals it.

## Control saving

Choose **Temporary chat** to start a fresh thread without adding messages to saved history. Switching clears the current on-screen conversation and draft. Copy any unsaved text you need first. Use **New chat** or open a saved conversation to end temporary mode. Closing chat also ends it. Existing history and retention rules stay in effect. If saving is off or Temporary replies is enabled in your profile, new replies remain temporary.

## Where settings live

The dialog shows the save destination. Signed-in Private AI accounts with preferences loaded use account storage. Reload on another device to pick up changes. If another tab saved first, reload before editing again. Resetting all personal preferences includes appearance.

Browser-only preferences use local storage for this site and browser profile. Other people using that browser profile may see them. Clearing site data removes them. If storage is blocked, you can still preview changes.

## Upgrade notes

Version 1.18.3 uses the settings payload from [migration 011](migrations/011_user_preferences.sql). No new environment variables, migration or document reindex are needed. Existing answer backgrounds remain selected. The versioned `POST /v1/preferences/appearance` request replaces the appearance group and preserves other account preferences. A stale version returns HTTP 409.
