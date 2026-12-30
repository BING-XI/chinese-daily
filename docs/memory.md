# Memory, scores and scheduling

This document explains how memory scores are calculated, what score ranges represent, how same-day follow-up reading works, and how extra rounds choose filler words. Individual test rules are in [Reading tests and meaning](reading.md), [Writing on the pen display](writing.md), and [Speaking, tones and sounds](speaking.md); overall lesson order is in [A day's lesson](lesson.md).

## Memory score

Each memory score (`chinese_daily/memory.py`) is the product of two terms:

$$\text{score} = \text{consolidation} \times \text{recall}$$

- **Recall** starts at 100% on the day a word passes and halves every `half_life` days afterwards.
- **Consolidation** tracks `days`, the count of right days minus penalties from misses, mapped through a log-odds curve so each consecutive right day closes a smaller fraction of the gap to 100%: 75% after 1 perfect day, 81% after 2, 86% after 3, 90% after 4, 93% after 5, and 99% after 10. Displayed scores are floored and capped at 99%, so no score ever reads 100%.

When a new word is first passed on its learning day, its starting memory is computed from the mean score of all tries that day (including practice tries). A perfect first day gives `days = 1` (75% consolidation) and `half_life = 1.71` days (falling to 50% the next day). Any try below 100% reduces both `days` and `half_life` (`1.71 × 2^(mean - 1)`).

On later days, every try in the same direction (lesson and practice) updates the memory from where it stood at the start of the day. Those tries combine into a single weighted grade where each subsequent try carries one tenth of the weight of the try before it, so the first try after the gap contributes at least 90% of the grade. If the first try after a gap fails (below 90% in reading or speaking, or below 75% in writing), its grade is rescaled below 50% so partial credit never inflates `half_life` or `days`:

- A grade of **50%** leaves `half_life` and `days` unchanged.
- A grade of **100%** doubles `half_life` and adds 1 to `days`.
- A grade of **0%** quarters `half_life` (never below `MIN_HALF_LIFE`, half the initial half-life) and subtracts `max(1, days / 2)` from `days`.
- Grades in between follow a smooth exponential curve (for example, 90% multiplies `half_life` by roughly 1.8, and 25% multiplies it by roughly 0.56).

Positive updates are scaled by how far the word had progressed towards its due date, so reviewing a word early raises its memory less; drops always apply in full. A word answered right consistently returns after 1, 2, 3, 7, 15, 31, 63 … days. Whenever the memory rules change (`MEMORY_RULES`), stored memories rebuild automatically from the recorded attempt history.

Each word keeps three independent memories: **reading**, **writing**, and **speaking**. Reading is updated by reading tests and credited sentences, and also receives a small practice boost when you pass a character-only speaking test or a meaning-only writing test on a word with healthy reading memory. Writing is updated by writing tests (including characters written right inside longer words, capped at a 30-day half-life; see [Scoring](writing.md#scoring)), and speaking only by speaking tests. Any direction whose score falls below **65%** (`THRESHOLD = 0.65`) makes the word due in that direction. Writing counts only when a pen display is connected and **Characters** is enabled; speaking counts only when a microphone and speech model are available and **Speech** is enabled.

When you already have learned words that have not yet begun writing or speaking, those missing directions enter gradually (`BACKFILL_PER_DAY = 3` per day when caught up, 1 per day when overdue words exceed your round size, and paused while overdue words exceed twice your round size). Backfilled speaking tests on previously learned words pass on a single right try (80% or higher).

For multi-character words not yet passed in writing, if every constituent character already has at least 80% writing consolidation in other learned words (two right days), the new word inherits the writing memory of its weakest character (`memory.inherit`). Its first writing test is therefore treated as a review that passes on a single right try.

## Score range

Scores are displayed as ranges (such as `40–75%`) because `half_life` is an estimate. After `n` tested days, the true half-life may be up to $4^{1/\sqrt{n}}$ times shorter or longer (`SPREAD = 4.0`). The low end of the range uses the shortest half-life estimate and the high end uses the longest:

- On the day a word passes, both ends equal the point score (a miss leaves the range open until the word passes again).
- On subsequent days, the low end drops faster than the point score while the high end drops more slowly, narrowing as the word accumulates more tested days.

Word pages and result cards display the range as chips (on a result card, reflecting the score after the try just made). The word list draws each range as a horizontal bar filled darkly to the low end, shaded lightly to the high end, with a tick mark at the point score and a notch at the 65% due line. Due checks always use the point score; the low end is used to weight random filler words in extra rounds.

## Same-day follow-up reading

A word learned today is scheduled for same-day follow-up reading after three widening intervals (`memory.FOLLOW_UPS`): **5 minutes**, **30 minutes**, and **3 hours**.

Initial learning tries up to and including the try that first passes the word do not consume follow-up slots. Once the word has passed its initial reading test, each gap is measured from the latest reading try:

- A right try after the current gap has elapsed advances to the next gap.
- A miss resets the schedule back to the 5-minute gap.
- A nearly right try leaves the current gap unchanged.

Because intervals are checked by wall-clock time whenever the window opens (and appended to an active round when a gap expires mid-round), they adapt to whatever sittings you have during the day: returning two hours after learning a word satisfies the 5-minute gap, and the 30-minute gap starts from that try. If the word still has a writing test waiting, follow-up reading waits until after writing.

Follow-up tries count as practice tries, so on a word's learning day they factor into its starting mean score. A single right try clears a follow-up step (even after an earlier miss), while a wrong answer returns after two other pages. Due follow-ups light up the tray dot, increment the badge count, and trigger scheduled desktop reminders when the window is hidden or minimised, though a finished day stays finished and any uncompleted follow-ups expire at the end of the study day because the word is due tomorrow regardless. The done page displays how many words await follow-up reading and when the earliest becomes ready; a passed word's result card shows the time until its next same-day check.

## Filling a round

When an extra round (**Keep going**) has fewer due words than **Words in a round**, it fills the remaining slots with words not yet due:

1. Up to 3 words that are well learned in both reading and writing (consolidation at least 87% in both, roughly three right days), prompted from pinyin alone or meaning alone (see [Scoring](writing.md#scoring)).
2. Randomly drawn learned words weighted by `(1 - low_bound) / (1 + tries_today)` for each eligible direction. Weaker and less-certain words appear more often, words already tested repeatedly today step aside, and strong words still resurface occasionally.

A single-character word is not selected for writing in a round that already writes a longer word containing that character unless no other eligible test remains. Tests of non-due words count like any other try, except that right answers raise memory less when taken early, whereas misses count in full.
