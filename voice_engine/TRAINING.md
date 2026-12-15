# Recording, preparing and training her voice

> You can also do all of this from the SPIDY app (consent, takes, training, preview, removal) once the
> voice server's admin API is on: see "Train her voice from the app" in DEPLOY.md. This guide is the
> command-line path, and the place to read what makes a good recording.

## 1. Consent (5 minutes)

1. Print the line and the statement:
   `python -m spidy_voice consent line --full-name "Her Full Name" --owner "Your Name"`
2. She reads the full statement, and if she agrees, records herself reading the **consent line** (a phone voice memo is fine).
3. Register it:
   `python -m spidy_voice consent create --speaker her --full-name "Her Full Name" --owner "Your Name" --relationship partner --audio consent.m4a`
   - With faster-whisper installed, the recording is transcribed and must match the line. Without it, the check is skipped and the record says so.
   - Use `--language ta` if she reads a Tamil translation of the line.

She can withdraw at any time: `python -m spidy_voice consent revoke --speaker her`. Then delete the voices and data (see the end of this guide).

## 2. Record (the part that decides quality)

**How much speech** (clean speech after cutting; the prepare report counts it for you):

| Route | Minimum | Better | Source |
|---|---|---|---|
| Zero-shot (XTTS, Chatterbox) | 10 s of clean clips | 1–3 min to choose from | Assumption |
| ElevenLabs instant clone | 1 min | 2 min | Assumption |
| XTTS fine-tune | 10 min | 30–60 min | Assumption |
| Piper fine-tune | 30 min | 1–2 h | Assumption. Piper's docs show good voices from 0.9–4 h |
| ElevenLabs professional clone | 30 min | 2–3 h | ElevenLabs docs (her own account only) |

**How to record:**
- A quiet room with soft furnishings: a bedroom or a closet full of clothes is better than a kitchen. No fan, AC or TV.
- Keep the phone or microphone **20–30 cm** from her mouth, at the same distance every time. Record at the highest quality the app offers; WAV is best.
- Natural speaking voice, as if talking to a friend. Not reading-aloud voice, not whispering, not shouting.
- **Variety:**
  - questions, statements and lists;
  - numbers, dates and times;
  - names of places in Dubai;
  - calm, cheerful and concerned tones;
  - short and long sentences.
  
  SPIDY will say things like "Your visa expires in 26 days", so record sentences like that.
- For **Tamil or Tanglish**, record those separately and prepare them with `--language ta`. Train one voice per language for Piper.
- Record in sessions of 10–15 minutes, with breaks. Her voice changes when she is tired.
- WhatsApp voice notes work, but they are compressed. Use them for zero-shot tests, not for the voice you keep.

**What to read:** any natural text works. Good sources:
- SPIDY-style sentences (the script in `backend/app/voice/script.py` has 20 English lines);
- news paragraphs;
- book passages;
- her own messages.

## 3. Prepare

```bash
python -m spidy_voice prepare --speaker her --input ./recordings --language en
```

This does the following:
- decodes any format and cuts the audio at pauses into 2–12 s clips;
- rejects clips that are too quiet, clipped, noisy or mostly silence;
- levels the volume;
- transcribes the clips with Whisper.

It writes these to `data/speakers/her/dataset/`:
- `wavs/`: the clips;
- `metadata.csv`: transcripts for XTTS;
- `piper.csv`: transcripts for Piper;
- `reference/`: the 5 cleanest clips;
- `report.md`: the result of each check, and whether there is enough speech for each route.

**Review the transcripts by ear before training.** Whisper mishears names. In testing, "Sheikh Zayed" became "Cheeks Aid".
- Fix lines in both `metadata.csv` and `piper.csv`.
- Delete clips with laughter, coughs or someone else's voice.

Better Whisper models transcribe better but run slower: set `VOICE_WHISPER_MODEL=medium` or `large-v3` in `.env`. Use them for Tamil.

## 4a. Zero-shot (no training)

```bash
python -m spidy_voice voice create --name her-xtts --speaker her --engine xtts --languages en,hi --refs 3
python -m spidy_voice voice create --name her-cb --speaker her --engine chatterbox --model multilingual --languages en,hi
python -m spidy_voice say --voice her-xtts --text "Good morning. Lina's visa is due in March." --out t.mp3
```

- **XTTS:** first read the licence (non-commercial) at https://huggingface.co/coqui/XTTS-v2/blob/main/LICENSE.txt. If you accept it, set `COQUI_TOS_AGREED=1` in `.env`.
- **Chatterbox:** its `nano` model (English) is the one meant for CPUs.
- **Similarity:** try different reference clips. Replace `data/voices/<name>/refs/*`, or re-run prepare with your best recording first.

## 4b. ElevenLabs instant clone

Only do this if she agrees to her recordings being sent to ElevenLabs.

1. Create an account on a paid plan.
2. Put `ELEVENLABS_API_KEY` in `.env`.
3. Run:
   ```bash
   python -m spidy_voice voice create --name her-el --speaker her --engine elevenlabs --files 10
   ```
4. Delete it there and here with `voice delete --name her-el`.

## 4c. Fine-tune XTTS (GPU)

You need an NVIDIA GPU. The upstream recipe does not state a minimum VRAM, so expect to need a recent card with plenty of memory.

```bash
pip install -r requirements-xtts.txt      # on the GPU machine
python -m spidy_voice train xtts --speaker her --out runs/her-xtts --language en --epochs 10
python -m spidy_voice voice create --name her-xtts-ft --speaker her --engine xtts --checkpoint runs/her-xtts \
       --base-dir runs/her-xtts/base --languages en,hi
```

The hyper-parameters follow the idiap `coqui-tts` recipe `recipes/ljspeech/xtts_v2/train_gpt_xtts.py`.
- Raise `--epochs` if it still sounds generic.
- Lower `--epochs` if it starts to sound unstable.

## 4d. Fine-tune Piper (GPU; best voice for a CPU VPS, and it handles Tamil)

**On a Linux GPU machine**, a rented cloud GPU for a few hours is fine:

```bash
sudo apt-get install -y build-essential cmake ninja-build espeak-ng
git clone https://github.com/OHF-voice/piper1-gpl.git && cd piper1-gpl
python3 -m venv .venv && . .venv/bin/activate && pip install -e '.[train]' && ./build_monotonic_align.sh
```

1. **Download a medium base checkpoint** from https://huggingface.co/datasets/rhasspy/piper-checkpoints.
   - For commercial use, pick one whose dataset licence allows it (CC0 or CC-BY), **not** a Lessac one.
   - A female English base such as `en_US-hfc_female-medium` (CC BY 4.0, per Piper's licensing docs) is a natural start.
   - For Tamil, use a `ta_IN` base if one exists; otherwise any medium base works, since Piper's docs say warm-starting helps even across languages.
2. **Print the exact commands for your dataset:**
   ```bash
   python -m spidy_voice train piper --speaker her --out runs/her-piper --base-ckpt /path/base.ckpt \
          --language en --epochs 2000 --python /path/piper1-gpl/.venv/bin/python --dry-run
   ```
   Drop `--dry-run` to run the commands directly. They train and then export the ONNX model.

**How long:** Piper's docs say 2,000 epochs suits fine-tunes under ~5 h of audio. One epoch takes roughly 25 s per hour of audio on a 3090, so 1 h of audio is about 14 h of training.

**Then build the voice:**
```bash
python -m spidy_voice voice create --name her --speaker her --engine piper \
       --onnx runs/her-piper/en-her-medium.onnx --base-checkpoint en_US-hfc_female-medium --base-licence "CC BY 4.0"
```

Copy `data/` (consent, dataset, voices) to the VPS. The `.onnx` is what runs there, on CPU.

## 5. Judge the result

- **Listen with her.** Ask: is it recognisably her, natural, and right on names and numbers?
- **Compare engines** on the same 10 sentences.
- **Keep notes.** Nothing in this repo claims a similarity score until you have measured one.

## Deleting her data

```bash
python -m spidy_voice consent revoke --speaker her      # stops every voice of hers at once
python -m spidy_voice voice delete --name her           # also deletes ElevenLabs voices at ElevenLabs
rm -rf data/speakers/her runs/her-*                      # recordings, dataset and training runs
```
