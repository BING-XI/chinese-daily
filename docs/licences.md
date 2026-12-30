# Sources and licences

This document lists the datasets, models, recordings, and algorithms used by Chinese Daily together with their licences.

## Datasets and algorithms

- **HSK 3.0 word list and official pinyin:** [ivankra/hsk30](https://github.com/ivankra/hsk30) (MIT; [licence text](../licences/hsk30.txt))
- **Word frequencies:** [drkameleon/complete-hsk-vocabulary](https://github.com/drkameleon/complete-hsk-vocabulary) (MIT; [licence text](../licences/complete-hsk-vocabulary.txt))
- **Definitions:** [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) (CC BY-SA 4.0)
- **Character breakdowns:** [Make Me a Hanzi](https://github.com/skishore/makemeahanzi) `dictionary.txt`, derived from the Unicode Unihan database and CJKlib (LGPL 3; [licence text](../licences/makemeahanzi/LGPL), including the Unicode copyright and permission notice for Unihan data)
- **Stroke outlines and centre lines:** Make Me a Hanzi `graphics.txt`, derived from Arphic's AR PL KaitiM GB and AR PL UKai fonts (Arphic Public License; [English licence text](../licences/makemeahanzi/APL/english/ARPHICPL.TXT), Chinese text also in `licences/makemeahanzi/APL/`). Used directly for the writing pad's Brush style.
- **Stroke-checking algorithm:** Based on [Hanzi Writer](https://github.com/chanind/hanzi-writer)'s quiz method (MIT), reimplemented in Python
- **Example sentences:** [Tatoeba](https://tatoeba.org) (CC BY 2.0 FR)
- **Pitch tracking:** Probabilistic YIN algorithm as in [Tonara](https://github.com/dima-xd/tonara) (MIT), reimplemented in Python
- **Curated content:** Slang notes, plain meanings, similar-word comparisons, sound notes, course text, and poem translations are written for this project

## Models and recordings

- **Text to speech:** [Kokoro v1.1-zh](https://huggingface.co/hexgrad/Kokoro-82M-v1.1-zh) (`hexgrad/Kokoro-82M-v1.1-zh`, Apache 2.0)
- **Spoken-word recognition:** [Charsiu](https://github.com/lingjzhu/charsiu) `zh_xlsr_fc_10ms` (MIT)
- **Fallback sentence translation NLI grader:** [DeBERTa-v3-large NLI](https://huggingface.co/MoritzLaurer/DeBERTa-v3-large-mnli-fever-anli-ling-wanli) (`MoritzLaurer/DeBERTa-v3-large-mnli-fever-anli-ling-wanli`, MIT)
- **Native speaker recordings (pronunciation tests, tone drills, and word audio):**
  - [Lingua Libre](https://lingualibre.org) recordings on Wikimedia Commons (CC BY-SA 4.0 and CC0), attributed per speaker in `data/sources/lingua-libre/index.json`
  - [Shtooka / SWAC](http://shtooka.net/) Mandarin collections (`cmn-caen-tan` by Yue Tan, CC BY-SA 3.0 US; `chi-balm-hsk1` by Wei Gao and Vion Nicolas, CC BY 2.0 FR; `cmn-balm-congcong` by Association Shtooka, CC BY 3.0 US)
  - [audio-cmn](https://github.com/hugolpz/audio-cmn) Mandarin syllables by Chen Wang (CC BY-SA 3.0)
  - [mp3-chinese-pinyin-sound](https://github.com/davinfifield/mp3-chinese-pinyin-sound) Mandarin syllables
  - Additional Creative Commons human recordings assembled in [mandarin_audio_utilities](https://github.com/trevorld/mandarin_audio_utilities) (`chinese-lessons.com`, CC BY-NC-ND 3.0 US; Sinosplice and Forvo CC recordings, CC BY-NC-SA 3.0)
  - All active voices and licences are recorded in `data/audio/hearing/index.json` (imported by `tools/import_human_audio.py`)
- **Handwriting recognition:** [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) PP-OCRv5 server text recogniser (Apache 2.0; [licence text](../licences/paddleocr.txt)), converted to ONNX with [paddle2onnx](https://github.com/PaddlePaddle/Paddle2ONNX) (Apache 2.0) and stored in `data/paddleocr/`

## Bundled licence notices

Because `data/content.sqlite` and `data/paddleocr/` are tracked in this repository, the required licence texts for the two MIT word lists, Make Me a Hanzi (`COPYING`, `LGPL`, and `APL` verbatim in `licences/makemeahanzi/`), and PaddleOCR are shipped under `licences/`.

To satisfy the modification-notice clauses of the Arphic Public License, LGPL 3 / GPL 3, and the Unicode Unihan licence, `tools/build_content.py` and `tools/build_strokes.py` record how and when the `chars` and `strokes` tables were derived in `data/content.sqlite`'s `meta` table (`chars_notice` and `strokes_notice`).
