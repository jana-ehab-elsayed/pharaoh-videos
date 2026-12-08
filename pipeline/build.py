#!/usr/bin/env python3
"""Join the scene audio into one track and write the ASS caption file.

Input:  scenes.json ([{section, text, chips}, ...]) + <work>/scene_NN.mp3/.json from synth.py
Output: <work>/audio.wav, <work>/captions.ass, <work>/timeline.json
"""
import argparse, json, os, re, subprocess, sys

# ---------------------------------------------------------------------------
# Design config. This is the whole look of the video; everything else derives
# from it. Sizes are in pixels on a 1280x720 canvas.
# ---------------------------------------------------------------------------
GAP = 0.45              # silence between scenes, seconds
MAX_CHUNK = 105         # characters before a caption is split again on commas
TERMINAL = ".,،:؛!؟"    # stripped from the end of every caption
PANEL_W, PANEL_H = 580, 720
CAPTION_FONTSIZE = 44   # tuned against the render ffmpeg build; check a frame after upgrades
QUOTE_MATCH = "لا تجعل الميزان"   # caption that also gets the quote card
QUOTE_TEXT = "«لا تجعل الميزان غير متوان»"

STYLES = """[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Kicker,Amiri,29,&H00C9A227,&H00C9A227,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,66,596,62,1
Style: Title,Amiri,64,&H00F6EEDC,&H00F6EEDC,&H00101010,&H00000000,-1,0,0,0,100,100,0,0,1,2,1,7,64,596,100,1
Style: Sub,Amiri,28,&H00B9AE9C,&H00B9AE9C,&H00101010,&H00000000,0,0,0,0,100,100,0,0,1,1,0,7,66,596,186,1
Style: Sect,Amiri,34,&H00C9A227,&H00C9A227,&H00101010,&H00000000,-1,0,0,0,100,100,0,0,1,1,0,9,0,0,0,1
Style: Quote,Amiri,50,&H00D8B24A,&H00D8B24A,&H00101010,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,64,596,0,1
Style: Chip,Amiri,32,&H00CBB68A,&H00CBB68A,&H00101010,&H00000000,0,0,0,0,100,100,0,0,1,1,0,9,0,0,0,1
Style: Cap,Amiri,%d,&H00FFFFFF,&H00FFFFFF,&H00101010,&HB4000000,0,0,0,0,100,100,0,0,3,20,0,2,64,560,44,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" % CAPTION_FONTSIZE

TITLE_KICKER = "الصف الأول الثانوي، تاريخ مصر، الدرس الثاني"
TITLE_MAIN = "مجالات الحياة الاقتصادية"
TITLE_SUB = "الحياة الاقتصادية في مصر القديمة"
CHIP_Y = [306, 372, 438]
SECT_Y = 252


def run(cmd):
    out = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if out.returncode != 0:
        sys.stderr.write(out.stderr[-2000:])
        raise SystemExit("command failed: %s" % cmd)
    return out.stdout.strip()


def duration(path):
    return float(run('ffprobe -v error -show_entries format=duration -of csv=p=0 "%s"' % path))


def clean(text):
    text = text.strip().strip('"«»').strip()
    while text and text[-1] in TERMINAL:
        text = text[:-1].rstrip()
    while text and text[0] in "،,.:؛;!؟ ":
        text = text[1:]
    return text


def ts(t):
    return "%d:%02d:%05.2f" % (int(t // 3600), int((t % 3600) // 60), t % 60)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes", default="scenes.json")
    ap.add_argument("--work", default="work")
    args = ap.parse_args()
    work = args.work
    with open(args.scenes, encoding="utf-8") as fh:
        scenes = json.load(fh)

    bases = ["scene_%02d" % i for i in range(len(scenes))]
    for b in bases:
        for ext in (".mp3", ".json"):
            if not os.path.exists(os.path.join(work, b + ext)):
                raise SystemExit("missing %s%s - run synth.py first" % (b, ext))

    # 1. audio: decode to wav and concatenate with fixed gaps
    silence = os.path.join(work, "sil.wav")
    run('ffmpeg -y -v error -f lavfi -i anullsrc=r=44100:cl=mono -t %s "%s"' % (GAP, silence))
    listfile = os.path.join(work, "audio_list.txt")
    with open(listfile, "w") as fh:
        for i, b in enumerate(bases):
            run('ffmpeg -y -v error -i "%s" -ar 44100 -ac 1 "%s"' %
                (os.path.join(work, b + ".mp3"), os.path.join(work, b + ".wav")))
            fh.write("file '%s'\n" % (b + ".wav"))
            if i < len(bases) - 1:
                fh.write("file 'sil.wav'\n")
    audio = os.path.join(work, "audio.wav")
    run('cd "%s" && ffmpeg -y -v error -f concat -safe 0 -i audio_list.txt -c copy audio.wav' % work)
    total = duration(audio)

    # 2. captions from the sentence timings edge-tts returned
    starts, t = [], 0.0
    for b in bases:
        starts.append(t)
        t += duration(os.path.join(work, b + ".wav")) + GAP
    caps = []
    for i, b in enumerate(bases):
        with open(os.path.join(work, b + ".json"), encoding="utf-8") as fh:
            bounds = json.load(fh)
        for offset, dur, text in bounds:
            start = starts[i] + offset / 1e7
            dur = dur / 1e7
            parts = [p for p in re.split(r"(?<=،)\s*", text.strip()) if p.strip()]
            chunks, cur = [], ""
            for part in parts:
                if cur and len(cur) + len(part) > MAX_CHUNK:
                    chunks.append(cur)
                    cur = part
                else:
                    cur = (cur + " " + part).strip()
            if cur:
                chunks.append(cur)
            total_chars = sum(len(c) for c in chunks) or 1
            acc = 0.0
            for chunk in chunks:
                span = dur * len(chunk) / total_chars
                caps.append([start + acc, start + acc + span, clean(chunk)])
                acc += span
    fixed = []
    for start, end, text in caps:
        if fixed and start < fixed[-1][1] + 0.05:
            start = fixed[-1][1] + 0.05
        if end <= start + 0.3:
            end = start + 0.3
        fixed.append([start, end, text])
    caps = fixed

    # 3. ASS: title block, per-scene section label and keyword lines, quote card, captions
    events = [
        "Dialogue: 0,%s,%s,Kicker,,0,0,0,,{\\fad(500,400)}%s" % (ts(0.4), ts(total), TITLE_KICKER),
        "Dialogue: 0,%s,%s,Title,,0,0,0,,{\\fad(500,400)}%s" % (ts(0.4), ts(total), TITLE_MAIN),
        "Dialogue: 0,%s,%s,Sub,,0,0,0,,{\\fad(600,400)}%s" % (ts(0.6), ts(total), TITLE_SUB),
    ]
    for i, scene in enumerate(scenes):
        start = starts[i]
        end = start + duration(os.path.join(work, bases[i] + ".wav")) + (GAP if i < len(bases) - 1 else 0.3)
        section = (scene.get("section") or "").strip()
        if section:
            events.append("Dialogue: 0,%s,%s,Sect,,0,0,0,,{\\an9\\pos(640,%d)\\fad(400,300)}%s"
                          % (ts(max(0, start - 0.2)), ts(end), SECT_Y, section))
        for j, chip in enumerate((scene.get("chips") or [])[:3]):
            events.append("Dialogue: 0,%s,%s,Chip,,0,0,0,,{\\an9\\pos(640,%d)\\fad(450,300)}%s"
                          % (ts(max(0, start - 0.1)), ts(end), CHIP_Y[j], chip))
    for start, end, text in caps:
        if QUOTE_MATCH and QUOTE_MATCH in text:
            events.append("Dialogue: 1,%s,%s,Quote,,0,0,0,,{\\fad(400,300)}%s" % (ts(start), ts(end + 0.6), QUOTE_TEXT))
            break
    for start, end, text in caps:
        events.append("Dialogue: 2,%s,%s,Cap,,0,0,0,,%s" % (ts(start), ts(end), text))

    with open(os.path.join(work, "captions.ass"), "w", encoding="utf-8") as fh:
        fh.write(STYLES + "\n".join(events) + "\n")
    with open(os.path.join(work, "timeline.json"), "w", encoding="utf-8") as fh:
        json.dump({"total": total, "scenes": len(scenes), "captions": len(caps),
                   "starts": starts, "caption_events": caps}, fh, ensure_ascii=False)
    print("audio %.1fs, %d scenes, %d captions, longest %d chars"
          % (total, len(scenes), len(caps), max(len(c[2]) for c in caps)))


if __name__ == "__main__":
    main()
