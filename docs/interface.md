# Window, shortcuts and settings

This document covers window behaviour, visual conventions, navigation, test toggles, keyboard shortcuts, and Settings. Lesson structure is in [A day's lesson](lesson.md); skill-specific pages are described in [Reading tests and meaning](reading.md), [Writing on the pen display](writing.md), and [Speaking, tones and sounds](speaking.md).

## Window layout and feedback

The window opens in a widescreen desktop layout (`1320×880`, maximised on first show) with a persistent left sidebar (`DesktopSidebar`, visible automatically at 980 px wide or more and toggled via `☰` in the top bar). The sidebar keeps navigation links with live counts, a **Today's progress** summary, and a clickable **Hardware & engine** panel (active microphone with live level meter when listening, pen display, audio output and volume, and translation grader). When the sidebar is visible, duplicate top-bar shortcuts (**Word list**, **Settings**) and in-page pronunciation tabs hide automatically; collapsing the sidebar restores them. On Home, the right-hand dashboard displays **Queue breakdown**, clickable **Up next in this round** word chips, an **AI news reader** teaser when unread news is cached, a clickable **Pronunciation course** summary, and unlocked poems.

Dense pages expand into multiple columns: group results display up to **4 cards to a row**, word pages place meanings beside etymology (with clickable stroke animations and cross-links), writing tests lay words across rows, and the word list uses up to 2 columns. Short pages and reading pages (course lessons, sound notes, tone explainers) stay centred in a narrow column, and card-grid pages (group results, similar words, look-alikes) draw cards directly on the page background. The progress bar under the header appears on round, course, and drill pages and hides on reference pages.

Pressing **Esc** backs out of subpages, stops active practice runs, exits look-back history, clears Word-list search, or cancels Settings; on Home, Done, and active lesson pages it hides the window to the tray (as does closing the window button or clicking the tray icon while visible and unminimised), preserving your active page, typed answers, pad strokes, and in-progress runs while hiding the writing pad and pausing the microphone. Reopening the window restores the page as you left it, re-showing the pad and resuming the microphone if active (including on course saying drills), unless a new study day has started, hardware availability changed while idle on Home or Done, or an idle Home or Done page now has a return round or due follow-ups waiting (`LessonWindow._needs_prepare`). A `QLockFile` guard ensures only one desktop instance runs at a time, and if a pen display disconnects mid-test the writing pad hides cleanly.

### Visual conventions

- **Marks vs. tone colours:** Right (`✓`), nearly right (`≈`), and wrong (`✗`) use ink marks and percentages rather than red/green status colours, so red, orange, green, and blue mean tones 1–4 exclusively across the app.
- **Wrong syllables:** Typed or heard syllables appear in their own tone colour. An incorrect syllable is struck through with `≈` (wrong tone) or `✗` (wrong sound), followed by the expected syllable in its tone colour (for example, `yǒu shí` ~~`hòu`~~ `≈ hou` when `you3shi2hou4` is typed for 有时候).
- **Score bars and highlights:** Score bars draw in ink with a notch at the **65%** due threshold, and unfinished boxes outline in ink. Primary action buttons, links, active cursor outlines, and unfilled comparison gaps use the app's accent red; filled comparison picks and highlighted characters use bold ink with an underline.
- **Typography:** Bold inline text renders at weight 600 (`theme.rich`) to match headings and buttons without Qt's heavy faux-bold at 700, and mixed-size rows (characters, pinyin, meanings) align on a shared baseline (`theme.on_baseline`).
- **Terminology:** Daily sessions are consistently called **rounds** (**Today's round**, **Again in this round**, **Words in a round**, **Open today's round**); **lesson** refers to a unit of the pronunciation course.

## First-run setup

When no `data/settings.json` file exists and no word has been begun, the window opens on a **Setup** page asking **You have** with toggles for **A pen display** and **A microphone** (pre-selected when detected). Clicking **Start** saves those choices as the **Characters** and **Speech** settings, opens the in-app guide once, and proceeds to the home page. On the home and done pages, "No pen display found" appears beside **Characters** only when **Characters** is switched on and no pen display is connected.

## In-app guide

Pressing **G** or clicking **Guide** on the home, done, or setup page opens the in-app guide (`chinese_daily/guide.py`), summarising daily rounds, test rules, memory scores, and keyboard shortcuts using live values from Settings and the scoring modules.

## Pronunciation tabs

Four pronunciation pages share matching navigation entries in the sidebar (and a tabbed bar when the sidebar is collapsed): **Pronunciation · C**, **Tone drills · T**, **Sounds guide · V**, and **Tone mistakes · M**. Each letter key opens its page directly from Home, Done, or any other pronunciation page, and **Back** returns to the page you opened them from.

## Test toggles

The **Tests** toggle row on the home and done pages switches individual test modes on (filled red) or off and immediately rebuilds the round:

- **Characters:** Writing tests on a connected pen display.
- **Pinyin:** Pinyin input on reading tests.
- **Tones:** Tone numbers and spoken tone checks. Switching **Tones** off removes tone boxes, ignores tone errors, and omits tone explainers and course tone steps.
- **Meaning:** English meaning input on reading and sentence tests.
- **Speech:** Spoken tests using the microphone and speech model.

At least one of **Meaning** and **Pinyin** always remains on (when only one is active, its button disables). With **Pinyin** off, reading tests score 100% for a right meaning, 50% for nearly right, and 0% for wrong; with **Meaning** off, reading tests score pinyin alone. Pinyin-only writing prompts require **Meaning** on, and meaning-only writing prompts require **Pinyin** on.

## Word list

Pressing **W** opens the word list from the home page, done page, or between tests inside a round (on results, new-word pages, comparison pages, explainers, and revealed sentences or poems; unavailable on unanswered tests). Each row shows the word, pinyin, a play button, glosses, and range bars for Reading and (when enabled) Writing and Speaking; clicking a row opens the word's detail page (which includes clickable stroke-order animations, clickable cross-links to homographs and related compounds, an `×` button to remove user-added meanings, and **Practice word** outside an active round).

- **Order:** Sorts by **Newest** (most recently begun first) or **Lowest score** (lowest active direction score first).
- **Filters:** Chips filter to **All**, **Due**, **Weak / Leeches**, **HSK 1**, **HSK 2**, **HSK 3+**, **Polyphones**, or **Queued** (unbegun words queued via **Learn next**, with **Remove** buttons). Outside an active round, **Practice these** starts an isolated practice session from the filtered words without touching or completing today's round.
- **Search (`Ctrl+F`):** Filters by characters, tone-marked/numbered/plain pinyin (NFD-normalised so `ü`, `u`, and `v` match interchangeably), or meanings (including user-added meanings). Pressing **Enter** inside a non-empty search box opens the first matching word.

## Look-back history

**Back** at the bottom of a page lets you inspect up to 10 previous round pages (`BACK_PAGES = 10`) without losing your place, continuing across rounds within the same study day (cleared on study-day rollover or round reset). It is available on active round pages (including unanswered tests and copy pages), course-step pages, Home, and Done, and hidden while a sentence waits for grading.

Going back hides the writing pad and pauses the microphone cleanly; pressing **Next** (`Alt+Right`) returns through any intermediate pages back to the live page with typed text, scroll position, focus, pad visibility, and microphone state restored. When two or more pages back, a **Current** button jumps straight back to the live page in one step. Looked-back pages disable action buttons except audio replay, **Enter** / **Next**, **Alt+Left** / **Alt+Right**, **Esc**, and (on kept result pages) **Accept** (**A** or **1**–**9**) and **Add my meaning** (**Shift+A**). Accepting or adding on a looked-back result regrades the recorded attempt, recalculates memory from the day's tries, removes retries that are now passed, undoes whole-drawing misses or pending copies where applicable, and redraws the result (not available for unrecorded character mix-ups).

## Keyboard shortcuts

Keys typed while the writing pad has focus are forwarded directly to the lesson window (`LessonWindow.pad_key`), including typing into active text fields on pinyin-only or meaning-only writing tests. While looking back at an earlier page, navigation and editing keys wait until you return to the live page; only **Enter**/**Space** (advance), **Alt+Left**/**Alt+Right** (step back/forward), **R** (replay), **A**/**Shift+A**/**1–9** (accept/add on kept results), **P** (play recording), and **Esc** (hide) remain active.

Neither **Enter** nor **Check** submits an untouched test during its first second (`TEST_PAUSE = 1.0`), preventing an accidental double-tap from submitting an empty test; entering any input (typing, drawing a stroke, or picking a gap) unlocks checking immediately. Holding **Enter** or **Space** down does not auto-repeat.

| Key | Action |
|---|---|
| `Enter`, `Space` | Activate the primary footer button (check, continue, save in Settings, advance through look-back). In pinyin boxes, `Space` advances to the next syllable without a tone; on scrollable pages (word list, settings, pronunciation, revealed news, poems), `Space` scrolls down and `Shift+Space` scrolls up. |
| `Up`, `Down`, `Left`, `Right` | In text inputs, `Up` moves the cursor to the start and `Down` to the end (with `Shift` to select); in pinyin boxes, `Left`/`Right` step smoothly across syllable and tone boxes. On non-input pages, `Up`/`Down`/`PageUp`/`PageDown`/`Home`/`End` scroll the page. |
| `Alt+Left`, `Alt+Right` | Step backwards and forwards through look-back history. |
| `R`, `Ctrl+R` | Replay the current page's audio (`Ctrl+R` also works while typing in a text box). |
| `A` | Accept a rejected or nearly right meaning, sentence translation, OCR-flagged writing, or spoken word (works on live and looked-back results when one card is eligible). |
| `Shift+A` | Accept a rejected meaning and save it permanently to the word (`Add my meaning`). |
| `1`–`9` | Fill the first empty gap on a clickable comparison test, or accept card `1`–`9` on a group result (including looked-back results). |
| `1`–`5`, `0` | Pick a tone (`1`–`5`, with `0` also choosing neutral tone) in tone-hearing quizzes (both Pronunciation course and Tone drills), or pick sound choices `1`–`3` on course sound quizzes. |
| `Backspace` | Undo the last freehand stroke, remove the last tone digit or comparison pick, or re-record on speaking tests/drills. In empty input boxes, steps back to the previous box. |
| `Ctrl+Z`, `Ctrl+Shift+Z`, `Ctrl+Y` | Undo or redo text when a text box has edits to undo/redo, otherwise undo or redo a freehand stroke, comparison pick, or tone choice. |
| `P` | Play your own recording on speaking results. |
| `W` | Open the word list (from Home, Done, or between tests in a round). |
| `N` | Open the AI news reader (from Home, Done, or between tests in a round). |
| `C`, `T`, `V`, `M` | Open the pronunciation pages: Pronunciation (`C`), Tone drills (`T`), Sounds guide (`V`), and Tone mistakes (`M`). |
| `H` | Start hearing practice on Tone drills, Pronunciation, or a lesson's notes page. |
| `S` | Open Settings from any study page, including active tests. |
| `K` | Start another round (**Keep going**) from the done page. |
| `G` | Open the in-app guide (from any study page). |
| `F1`, `?` | Open the pinyin guide (keys `1`–`4` inside it play the four tones). |
| `Ctrl+F` | Focus and select the search box in the word list. |
| `Esc` | Exit look-back history, cancel Settings, clear Word-list search, stop an active practice drill, return from a subpage, or hide the window to the tray from Home, Done, or a lesson page. |

## Pinyin guide

Opening the pinyin guide (**F1**, **?**, or its link on Home, Tones, and test pages) displays `chinese_daily/pinyin_help.py`, explaining pinyin, the four main tones (with drawn pitch curves and audio playable by clicking or pressing `1`–`4`), neutral tone, connected tone pairs, and how to type tone numbers.

## Settings

Open Settings via **S** (from any study page, including mid-test), the top bar **Settings** button, the sidebar hardware panel, or **Settings…** in the tray menu. Opening Settings snapshots your current page so clicking **Cancel**, or saving changes that do not alter round composition (such as microphone, audio, font, or grading), returns to your active page immediately without losing progress (restarting the newly selected microphone if you were mid-speaking test). If you edit a round-structure setting mid-lesson, an inline warning appears and the primary button changes to **Save & rebuild round ⏎** before rebuilding the queue on Save. Pressing **Enter** saves Settings unless focus is inside the **llama.cpp server** field, where **Enter** refreshes the model list instead.

| Section | Setting | Details |
|---|---|---|
| **Rounds** | `Words in a round` | Maximum due words/comparisons tested per round (`1–200`, default `10`). |
| | `New words per day` | New words added automatically to each day's round (`0–50`, default `0`). |
| | `Sentences to read per day` | Sentences at the end of the day's first round (`0–50`, default `50`). |
| | `Study day starts (hour)` | Hour of day when a new study day begins (`0–23`, default `4`). |
| | `News reading` | Toggle **Include fetched news in daily sentences** to interleave unread AI news sentences into daily rounds. |
| | `News RSS feeds` | Comma-separated HTTP/HTTPS RSS feed URLs for the AI news reader, validated live. |
| **Display** | `Font` | Character font for reading pages: `Serif` (`Noto Serif CJK SC`) or `Sans serif` (`Noto Sans CJK SC`). |
| | `Writing pad` | Character style on the pen display: `Same as Font` (glyphs split from the active font) or `Brush` (Make Me a Hanzi Kai outlines; see [Splitting a character into strokes](writing.md#splitting-a-character-into-strokes)). |
| | `Pen display` | `Auto-detect` or a specific connected monitor to host the writing pad. |
| **Sound** | `Sentence voice (TTS)` | Kokoro Mandarin voice for sentences, news, and fallback words (`Female voice 1–3`, `Male voice 1–3`; default `zf_001`). Words and pronunciation drills play verified real human recordings. |
| | `Output` | Audio output device saved by system device name (`System default` or a specific output); refreshes automatically on device hotplug. |
| | `Microphone` | Audio input device saved by system device name (`System default` or a specific input), paired with a live **Mic level** meter and **Test mic** toggle. |
| | `Volume` | Playback volume slider (`0–100%`, default `100%`) with a **Test sound** preview button. |
| | `Play automatically` | Independent toggles for automatic playback on `New words`, `Writing tests`, `Answers to tests`, and `Sentences and poems`. |
| **Grading** | `llama.cpp server` | URL of a `llama-server` instance (default `http://127.0.0.1:8080`) with a live status line and **Refresh** button. Editing it triggers an asynchronous model list fetch off the UI thread. |
| | `Model` | Sentence translation grader: `NLI model` (local CPU fallback), `Auto (use loaded model)`, or any specific model fetched from the `llama.cpp` server (see [Sentence translations](reading.md#sentence-translations)). |
| **Start-up** | `Start at login` | Creates or removes the OS login autostart entry (`--tray`). |
| | `Reminder times` | Comma- or space-separated `HH:MM` notification times (`00:00–23:59`, default `19:00, 21:30`), validated live; invalid entries display a warning and prevent saving. |
