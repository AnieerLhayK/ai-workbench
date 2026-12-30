# Accepted e-Chatter visual specification

The PNGs are the original user-approved image-generated references: light/dark
main, settings, character registry, engineering confirmation and revision review.
They are design artifacts, not application data or bundled example characters.
Since the 2026-12-23 refinement below they are historical references for
structure and information architecture only; colour, type and sizing follow
`frontend/e-chatter/src/style.css`.

The implementation retains the sidebar width, nested session tree, neutral
surfaces, restrained blue accents, fixed composer and shortcut order. The Doctor
button stays at the far right. Deliberate functional differences are version
labels, an explicit synthetic-demo disclaimer, a neutral assistant icon, a folder
creation affordance and an accessible temporary-skill attachment action.

Visual checks compare screenshots at 1536 × 1024 and inspect the native Qt host.
The source build uses local system fonts; platform rendering can differ slightly
from the generated reference. Screenshots and runtime probes belong in external
staging, not this directory.

## Confirmed multi-Agent extension (2026-10-19)

`models.png` and `agent-settings.png` govern the added controls. Keep the existing
sidebar/message/window implementation: only the Models popover and inline Agent
settings are extended. Agent changes live only in Settings via the existing
bottom-left status. Models controls conversation-by-Agent preferences. Synthetic
paths/models/copy in the reference are examples, not live configuration. Light
and dark variants use existing application tokens. The diagnostic shortcut is
lowercase `doctor`; preserve its stethoscope and far-right position.


## Confirmed Swiss refinement (2026-12-23)

The user approved a refinement that supersedes the layout notes above where
they conflict. Interactions, copy, handlers and data contracts are unchanged.

- Palette: warm off-white / Gruvbox Material tokens mirrored from `theme.py`,
  one functional accent. The accent is reserved for send, the current-session
  marker, focus rings and selected states; "新建会话" is a neutral button.
- Type scale tokens: UI 14–15px, prose 17px, titles 22px, display 28px.
  Header height 56px; sidebar 272px (narrower at small widths).
- Messages: no avatars. A 720px reading column; user messages are right-aligned
  bubbles, assistant replies are flush-left prose under a small speaker line.
- Composer: the former shortcut row lives inside the composer card as ghost
  buttons. Order is kept — attach, 引用 Skill, Generator, Maintainer, Characters
  on the left; lowercase `doctor` (stethoscope), Models and send on the right,
  so `doctor` remains the right-most shortcut.
- Popovers close on Esc (focus returns to the trigger) or outside click, and
  only one is open at a time. Error toasts persist until dismissed; notices
  auto-dismiss after 4.5 s, pausing on hover or focus.
- Settings, registry, review and dialogs keep their structure and adopt the same
  tokens, radii (6/8/12/16px) and control states.
