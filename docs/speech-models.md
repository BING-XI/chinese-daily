# Speech models

This document describes the local models used for speech synthesis and speech recognition, how they resolve cached files, and how they run in background processes. Speaking test scoring is covered in [Speaking, tones and sounds](speaking.md); CLI commands for audio tools are in [Building, testing and tools](development.md).

## Text to speech and verified word recordings

For individual words, `chinese_daily/audio.py` prefers verified native recordings and Qwen3-TTS cloned clips indexed in `data/audio/hearing/index.json` (`hearing.word_clips`) before falling back to Kokoro TTS. When **Word accent** in Settings is set to **Northeastern / Harbin Putonghua** (`word_accent = "northeastern"`, the default), verified Northeastern Putonghua voices play first in alternating female/male order, falling back to real Lingua Libre human recordings and general verified clones where no Northeastern clip exists yet, and cycling through each word's voices on repeated playback. `tts.prefetch_list` skips words that already have verified clips.

Spoken Mandarin audio for sentences, news, poems, comparison examples, and unindexed fallback words is generated locally by Kokoro v1.1-zh (`hexgrad/Kokoro-82M-v1.1-zh`, Apache 2.0) in a dedicated background process (`python -m chinese_daily.tts`). The model loads from the Hugging Face Hub cache (`chinese_daily/paths.py:hf_hub_cache`), resolved in this order:

1. `HF_HUB_CACHE`, if set;
2. `HF_HOME/hub`, if `HF_HOME` is set;
3. `XDG_CACHE_HOME/huggingface/hub` (or `~/.cache/huggingface/hub` by default).

The worker runs on CUDA when available (falling back to CPU automatically if CUDA runs out of memory), prefetches today's audio shortly after login when started in the tray, and synthesises missing clips on demand.

Because Kokoro was trained on full sentences and can add stray artefacts to isolated words, single words are synthesised inside a short carrier sentence (`下面是：…。`) and sliced cleanly using the model's predicted phoneme durations.

To make Kokoro pronounce heteronyms using the course's exact pinyin (for example, 还 `hái` instead of `huán`, or 很长时间 with `cháng` instead of `zhǎng`), `Speaker._forced_words` temporarily injects the target word readings into `pypinyin`'s `PHRASES_DICT` and `jieba`'s segmentation dictionary for every word, tone example, poem, and comparison-example synthesis, then restores both global dictionaries (and retrains `mmseg`) in its `finally` block. That guarantees a forced reading in one clip never leaks into subsequent clips. Comparison-example clips (`kind="example"`) are named by a hash of the filled sentence so edited sentences automatically generate fresh audio.

`tools/check_audio.py` spot-checks generated clips by transcribing them with `Systran/faster-whisper-large-v3` (Whisper cannot judge tones, but catches mumbled or wrong words).

## Pinyin guide tone examples

Because Kokoro blurs tones on isolated single syllables (its `麻 má` and `马 mǎ` both dip and rise), the pinyin guide's four main tone examples (`chinese_daily/pinyin_help.py`, backed by `tts.TONE_EXAMPLES`: `mā 妈`, `má 麻`, `mǎ 马`, `mà 骂`) are generated from a single level `mā 妈` recording reshaped to textbook Chao pitch contours via TD-PSOLA (`chinese_daily/pitch.py`, which also provides the probabilistic YIN pitch tracker). The fifth example (`ma 吗`, neutral tone) is synthesised directly with forced pinyin.

## Speech recognition

Spoken answers are analysed by Charsiu's Mandarin frame-level classifier (`charsiu/zh_xlsr_fc_10ms`, MIT: XLS-R fine-tuned to label each 10 ms frame with silence, a pinyin initial, or a tone-marked final), loaded from the same Hugging Face Hub cache in a separate worker process (`python -m chinese_daily.listen --serve`).

Unlike dictation models such as Whisper, which decode whole words from context and silently correct wrong tones, Charsiu scores individual phonetic segments directly. Because Charsiu's tone heads were trained on continuous speech, a lightweight linear classifier trained on native Lingua Libre single-word recordings (`chinese_daily/tone_model.json`) calibrates its tone probabilities for isolated words (see [Judging and scoring](speaking.md#judging-and-scoring)).
