# Sources and licences

Where the app's data, models and recordings come from, and the licence of each.

- HSK 3.0 word list with official pinyin: [ivankra/hsk30](https://github.com/ivankra/hsk30) (MIT; [its licence](../licences/hsk30.txt))
- Word frequencies: [drkameleon/complete-hsk-vocabulary](https://github.com/drkameleon/complete-hsk-vocabulary) (MIT; [its licence](../licences/complete-hsk-vocabulary.txt))
- Definitions: [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) (CC BY-SA 4.0)
- Character breakdowns and stroke data: [Make Me a Hanzi](https://github.com/skishore/makemeahanzi) `dictionary.txt` and `graphics.txt` (LGPL 3)
- Stroke checking: the method of [Hanzi Writer](https://github.com/chanind/hanzi-writer)'s quiz (MIT), rewritten in Python
- Sentences: [Tatoeba](https://tatoeba.org) (CC BY 2.0 FR)
- Hearing spoken words: [Charsiu](https://github.com/lingjzhu/charsiu)'s `zh_xlsr_fc_10ms` model (MIT)
- Recordings the tone classifier was trained on: [Lingua Libre](https://lingualibre.org) recordings on Wikimedia Commons (CC BY-SA 4.0 and CC0), each by the speaker named in `data/sources/lingua-libre/index.json`
- Voices of the questions on hearing tones: [Qwen3-TTS](https://github.com/Qwen/Qwen3-TTS) `Qwen3-TTS-12Hz-1.7B-Base` (Apache 2.0), cloned from the Lingua Libre speakers named in `data/audio/hearing/index.json`, alongside those speakers' own recordings
- Reading a character drawn whole: [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR)'s PP-OCRv5 server text recogniser (Apache 2.0; [its licence](../licences/paddleocr.txt)), converted to ONNX by [paddle2onnx](https://github.com/PaddlePaddle/Paddle2ONNX) (Apache 2.0) and kept, converted, in `data/paddleocr/`
- Pitch tracking of what you say: probabilistic YIN as in [Tonara](https://github.com/dima-xd/tonara) (MIT), rewritten in Python
- Slang notes, sound notes and poem translations: written for this project

The MIT licence asks that its copyright notice and text go with every copy, so the licences of the
two word lists are kept in `licences/` (since 5 December 2026), as `data/content.sqlite`, which is in
the repository, holds both lists.
