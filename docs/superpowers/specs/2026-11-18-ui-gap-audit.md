# Sanctuary UI gap audit

Date: 2026-11-18
Reference: Stitch export at `stitch_diya_ai_assistant_workspace` (chat workspace,
new chat, voice sanctuary, saved knowledge, glass loading, open workspace).

## Method and limitation

The plan calls for live screenshots at 1440×900, 1200×800, 921 px and 900 px.
Live capture requires the owner's server password once, and the plan forbids an
auth bypass or storing the password in the repo. Screenshots are therefore
**not captured yet**; this audit is a source-level comparison of every widget
against the reference PNGs, plus rendered-surface widget tests. Re-run the
capture step when the owner is at the machine.

## Findings

| # | Screen | Reference | Observed gap | Severity | Fix file | Status |
| - | ------ | --------- | ------------ | -------- | -------- | ------ |
| 1 | Sidebar | `diya_chat_workspace_1` | None. Pinned 280 px with labels on desktop (breakpoint 920 px), collapsible rail on demand, 280 px drawer below 920 px. New-chat tile carries Ctrl/⌘ K hint. | — | `app_sidebar.dart` | Pass |
| 2 | Header | `diya_chat_workspace_1` | None at 1200 px: model pill, connection pill, Think Mode, voice, share, refresh, avatar all render (voice/share/refresh gate at 620 px, below which the mobile drawer carries them). | — | `chat_header.dart` | Pass |
| 3 | Chat | `diya_chat_workspace_1` | User card is right-aligned and capped at 620 px; assistant card is flat in the 840 px column with surface panels for code, quotes and tables. The mockup's user card is uniformly rounded, so the rounded-corner treatment is kept rather than inventing a tapered corner. | low | `message_bubble.dart` | Accepted: mockup shows uniform radius |
| 4 | Composer | `diya_chat_workspace_1` | Pill omnibar with attach, speech-language menu, voice-conversation toggle, mic and send; send circle has its own 40 px box and no clipping. Think pill hides below 520 px, where the header pill still exposes it. | — | `composer_bar.dart` | Pass |
| 5 | Welcome / new chat | `new_chat_1` | Lamp orb and state chip centered; prompt cards form 2×2 at ≥620 px and stack below; RAG-mount row shows real indexed-chunk counts only. Mockup's sample mounts and session IDs are placeholders and were not copied. | — | `welcome_view.dart` | Pass |
| 6 | Voice sanctuary | `diya_voice_sanctuary_1` | Ring orb, state word, frequency strip, interrupt pill and transcript cards are all present; no control is hidden while speaking. State word is now driven by `VoiceStage` so Listening/Transcribing/Thinking/Speaking match the pipeline. | — | `voice_conversation_screen.dart` | Fixed |
| 7 | Saved knowledge | `saved_knowledge_1` | Four stat cards use real API values; browse row, search, filter chips, document cards and empty state exist. **Gap found:** DOCX/HTML files matched no filter chip (they appeared only under All) and the "Other" chip always showed 0. | high | `knowledge_page.dart` | Fixed: shared `_matchesFilter` drives both filtering and every chip count |
| 8 | Saved knowledge | `saved_knowledge_1` | Mockup shows "Add Note", "Web Clips" and a semantic cluster map. There is no backend for notes, web clips or cluster maps, and the design decision was to match real features only, so these were not added. | low | — | Accepted: no fake surfaces |
| 9 | Saved knowledge | `saved_knowledge_1` | Copy says "Add files to Diya's local memory" rather than offering a drag-and-drop target. Flutter desktop drag-and-drop needs a new dependency; browse does the real work. | low | `knowledge_page.dart` | Accepted: no new dependency for a demo path |
| 10 | Boot / connect | `diya_glass_loading_screen`, `diya_glass_open_workspace` | Frosted glass card over the sanctuary backdrop, real status line, no invented progress percentages; connection errors render through `ErrorNote`. | — | `boot_screen.dart`, `connect_screen.dart` | Pass |
| 11 | All screens | `sanctuary_of_thought/DESIGN.md` | Version badge reads `v0.1` (actual project version) while mockups show `v2.4`. Kept truthful version instead of inflating it. | low | `diya_tokens.dart` | Accepted: no version inflation |
| 12 | All screens | `DESIGN.md` | Contrast: dark muted `#C7C9D3` on canvas `#111319` ≈ 11.2:1; dark faint `#8C90A0` ≈ 5.7:1; light faint `#6F6777` on `#F6F4F7` ≈ 5.0:1. Gold stays on highlights, saved states and spark moments only. | — | `diya_tokens.dart` | Pass |
| 13 | All screens | — | Live screenshots at 1440/1200/921/900 px and per-screen re-capture after fixes. | blocker | — | Pending owner sign-in |

## Changes applied

- `knowledge_page.dart`: replaced the duplicated extension checks in
  `_visibleFiles` and the chip counts with one `_matchesFilter` helper.
  Non-PDF documents (Markdown, TXT, CSV, JSON, DOCX, HTML) now appear under
  "Notes"; anything else falls under "Other"; chip counts always agree with
  the filtered list.
- `voice_conversation_screen.dart`: state word now follows `VoiceStage`, so
  the voice surface reports the same stage the controller is in.

## Verification

- `flutter analyze`: no issues.
- `flutter test`: all tests pass.
- `flutter build windows --release`: succeeds.
- Remaining: owner-signed-in screenshot pass (row 13).
