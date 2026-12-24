# Design: an evening conversation

Built with the design kit (Hallmark's Floor and app-screen rules). Genre: atmospheric, kept calm. The one thing to remember: **the voice ring**, which moves with the real sound of you and of her.

No face, no hearts, no purple glow.

## Tokens

| Token | Light | Dark |
|---|---|---|
| `--bg` | `#f5f3ee` | `#121715` |
| `--panel` | `#ebe8e0` | `#19201d` |
| `--surface` | `#fdfcf9` | `#202824` |
| `--ink` | `#1c2320` | `#e7ece9` |
| `--muted` | `#54605a` | `#a2aea8` |
| `--line` | `#d5d1c6` | `#2f3a35` |
| `--accent` (her, primary action) | `#0e6757` | `#62c8b0` |
| `--on-accent` | `#ffffff` | `#08211b` |
| `--warm` (you speaking, mood) | `#a35f00` | `#e8a84a` |
| `--danger` | `#a3302a` | `#f08a82` |

Type: `"Segoe UI Variable Text", "Segoe UI", "Nirmala UI", sans-serif`. These ship with Windows and cover Tamil, so nothing is downloaded. Sizes 13, 15, 17, 20, 26. Line height 1.65 for messages (Tamil needs the room).

Radius: 8px controls, 16px message bubbles and panels. Spacing steps of 4px.

## Layout

Top bar: her name, then two tabs, `Talk` and `Dashboard`. State lives in the URL hash.

**Talk** (default). A single centred column, 720px at most. Messages scroll; hers sit left on `--surface`, yours right on `--panel`. A dock at the bottom holds: the voice ring, a text box, Send (or Stop while she replies), the mic button, and the `Tamil | English` mic switch.

**Dashboard.** Sub-tabs `Overview`, `Memory`, `Persona`, `Settings`, 960px at most. Overview: a row of plain figures, messages per day (bars), mood over time (line with gaps), hours of day, then health in plain words.

## Voice ring

A 56px circle beside the text box. Idle: thin `--line` outline. Listening: `--warm`, scales with mic level. Thinking: `--muted`, a slow opacity pulse. Speaking: `--accent`, scales with her voice level. With reduced motion it only changes colour. A text label beside it always names the state.

## States

Every data region has loading, empty, error and full states. Errors say what broke and what to do: "Ollama is not running. Start it, then press Try again." If voice models are missing, the mic is disabled with the reason, and typing still works. Deleting a fact is undone or confirmed; deleting all messages needs the word DELETE.

## Accessibility

Keyboard reaches everything; `:focus-visible` is a 2px `--accent` outline. Controls are at least 40px. Charts have a text table equivalent. Text contrast meets WCAG AA.
