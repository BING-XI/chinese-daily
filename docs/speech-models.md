# Speech models

The models that make the audio, and the model that hears you. What runs where, and why each was
chosen. How speaking tests use them is in [speaking](speaking.md); how to regenerate audio is in
[development](development.md).

## Text to speech

The voice is Kokoro v1.1-zh (`hexgrad/Kokoro-82M-v1.1-zh`, Apache 2.0), loaded from the shared
Hugging Face cache (`HF_HOME`, or `~/.cache/huggingface` where that is not set, as on Windows). It runs in a process of its own (`python -m chinese_daily.tts`), on
the GPU when there is one, prepares the day's words after login, and makes anything still missing
when it is asked for. A word is spoken with the pinyin the course gives it (还 hái, not huán),
inside a short carrier sentence which is then cut away, since Kokoro adds stray sounds to a word
spoken alone. The sentences of a comparison are read word by word with the course's pinyin
(很长时间 with cháng, where Kokoro alone would say zhǎng). Those readings last only while that
sentence is being made, so a 得 de in one sentence does not turn the 得 děi of another into de. Each
clip takes its name from a hash of the finished sentence, so an edited sentence gets a new clip.
`tools/check_audio.py` transcribes clips with Whisper as a spot check; Whisper cannot judge tones.

## The tone examples in the pinyin guide

Kokoro blurs the tone of a syllable spoken alone (its 麻 má and 马 mǎ both dip and rise), so the
pinyin guide's four tone examples are one level 妈 mā, reshaped to the pitch shapes a textbook gives
by TD-PSOLA (`chinese_daily/pitch.py`, which also holds a YIN pitch tracker).

## Hearing spoken words

Spoken words are heard by Charsiu's Mandarin model (`charsiu/zh_xlsr_fc_10ms`, MIT: XLS-R with a
classifier that labels each 10 ms slice with a pinyin initial, or a final and its tone), from the
same Hugging Face cache and in another process (`python -m chinese_daily.listen`). Dictation models
such as Whisper write characters and choose the likeliest word, and so put a wrong tone right
without ever saying so; this one labels sounds. Its tones were learned from running speech, so a
classifier trained on native recordings of single words corrects what it says of a word spoken alone
(see [the speaking tests](speaking.md#speaking-tests)).
