# pharaoh-videos

Turns a lesson script into a finished 1280x720 explainer video: Egyptian-Arabic voice, burned-in Arabic
captions, a picture that keeps moving (the portrait panel and the background both drift slowly, the
direction alternating from scene to scene), a soft dim at every scene change, a title block, a section
label, keyword lines and one quote card.
It runs as a GitHub Actions workflow on a standard `ubuntu-latest` runner. No paid service, no Google account,
no card, no secrets.

The pipeline here is the one that produced the sample lesson video (8:49, 14 scenes, 79 caption lines,
12.6 MB) end to end.

## What the job does

1. `pipeline/synth.py` sends each scene's text to edge-tts (the Microsoft Edge read-aloud voice) and saves one
   mp3 per scene plus the sentence timings edge-tts returns.
2. `pipeline/build.py` joins the scene audio into one track with fixed gaps, turns the sentence timings into
   one-line captions (splitting on commas, stripping terminal punctuation), and writes the ASS subtitle file
   with the title block, section labels, keyword lines and the quote card.
3. `pipeline/render.py` renders the mp4 with ffmpeg: background, portrait panel with a slow camera move
   (alternating in and out per scene), a short soft dim centred on each scene change, the ASS track burned
   in, the audio track with a short fade at the end. Each scene is rendered for exactly its own share of the
   narration, so the picture can never drift against the voice. A picture-on-picture crossfade is not used:
   the same portrait is on screen in every scene, so crossfading two framings of it ghosts the face.

## Files

```
.github/workflows/render.yml   the workflow (workflow_dispatch + repository_dispatch)
pipeline/synth.py              text -> voice, sentence timings
pipeline/build.py              voice + timings -> audio.wav, captions.ass, timeline.json
pipeline/render.py             ffmpeg -> out/<name>.mp4
assets/portrait.png            580x720 portrait panel (already cropped, no watermark)
assets/bg.png                  1280x720 background
assets/fonts/Amiri-*.ttf       the Arabic font the captions and titles use
assets/fonts/OFL.txt           Amiri's SIL Open Font License
scenes.json                    the script: the input to the whole pipeline
requirements.txt               edge-tts==7.4.2
```

## Input contract: scenes.json

A JSON array. One object per scene. One scene is one TTS request, one section of the video and one block of
keyword lines.

```json
[
  {
    "section": "أولاً: الزراعة",
    "text": "ارتبط المصري القديم بالأرض الزراعية ودافع عنها...",
    "chips": ["أرض الخيرات", "أربعة جوانب", "خير الأوطان"]
  }
]
```

- `section` - the gold label that appears while this scene plays. Use `""` for none.
- `text` - the narration exactly as it should be spoken. Captions come from this text.
- `chips` - up to three short keywords shown beside the panel. Extra items are ignored.

Reference point: the lesson in this repo is 5,997 Arabic characters and comes out at 8:49 at rate `-6%`,
about 1.4 MB per minute of video at CRF 20.

## Commands the workflow runs, in order

```bash
pip install -r requirements.txt
python pipeline/synth.py  --scenes scenes.json --work work
python pipeline/build.py  --scenes scenes.json --work work
python pipeline/render.py --work work --assets assets --out out/video.mp4
```

`synth.py` caches: if `work/scene_NN.mp3` and `work/scene_NN.json` both exist it skips that scene, so a
re-run after a failed job only redoes what is missing. Delete `work/` to force a clean voice pass.

## Runtime and environment

- Runner: `ubuntu-latest`, Python 3.12, ffmpeg from apt (the apt build has libass, which Arabic shaping needs).
- Job time: about 4 to 6 minutes for a 9-minute lesson; the workflow timeout is 40 minutes.
- Network: the runner needs outbound access to the edge-tts endpoint. Nothing else.
- Environment variables, all optional, all with defaults:
  - `VOICE` (default `ar-EG-ShakirNeural`)
  - `RATE` (default `-6%`)
  - `TTS_CONCURRENCY` (default `4`)
  - `OUT_NAME` (default `video`, used by the workflow only)
- Secrets: none. There is no key, token or account anywhere in this pipeline.

## Triggering it

- Manual or API: `workflow_dispatch` with inputs `scenes_json` (optional, the whole array as a string),
  `out_name`, `voice`, `rate`.
- From the site: `repository_dispatch` with `event_type: render_video` and
  `client_payload: {"scenes": [...], "out_name": "lesson-2"}`.
  Either path overwrites `scenes.json` for that run; with no payload the committed `scenes.json` is used.
- Result: the mp4 lands in the workflow artifact named `video` (14 days). Downloading an artifact from a public
  repo still needs an authenticated request: `GET /repos/{owner}/{repo}/actions/artifacts/{artifact_id}/zip`
  with a token that can read the repo. The run status comes from the usual Actions API.

## What this package does not do

- It does not read the PDF. The step that turns a lesson PDF into `scenes.json` was done by a model reading
  the pages and writing the narration; this pipeline starts at `scenes.json`. Whatever accepts the upload has
  to produce that JSON in the shape above.
- It has no absolute paths and no dependency on the machine that built it: everything it needs is in this
  folder. It was tested from a clean copy of exactly these files.

## Known risks, in order of how likely they are to bite

- edge-tts is an unofficial client for a Microsoft endpoint. It fails intermittently (a dropped connection
  before any audio). `synth.py` retries each scene up to 6 times, 3 seconds apart, and the job fails loudly if
  a scene still will not synthesize. Re-running the job resumes from the cache. If Microsoft closes the
  endpoint, the voice step breaks and there is no free drop-in replacement with the same quality.
- Caption size is tuned per ffmpeg build. The apt build on the runner can render the same ASS a little larger
  or smaller than the build used here. After the first run, look at one frame; the number to change is
  `CAPTION_FONTSIZE` at the top of `pipeline/build.py`.
- Keep `Spacing` at 0 in the ASS styles. Any positive letter spacing makes libass drop Arabic shaping and
  reverse the glyphs.
- The portrait is an AI-generated image. A public repo makes it public. The file here is already cropped so
  the generator's watermark is gone; the crop is baked into the image, nothing is painted over.
- Amiri ships under the SIL Open Font License; `assets/fonts/OFL.txt` is included and has to stay with the
  font in the public repo.

## Publishing, which this repo also does now

The workflow does not stop at the artifact. After rendering it:

1. creates (or updates) release `video-<slug>` with the mp4 as a public asset, so anyone can watch it
   without a GitHub account;
2. prepends the entry to `videos.json` and commits it, which is what the site reads.

An artifact alone is not public: downloading one needs an authenticated Actions call, so the release
asset is the file the site points at.

## Known gaps

- `scenes.json` is produced outside this repo, by the site's `/api/owner/render` route, which reads the
  lesson PDF with the AI gateway and sends the array here as a dispatch input.
