#!/usr/bin/env python3
"""Render the final mp4: portrait panel + slow zoom, background, burned-in ASS, audio."""
import argparse, json, os, subprocess


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="work")
    ap.add_argument("--assets", default="assets")
    ap.add_argument("--out", default="out/video.mp4")
    ap.add_argument("--crf", default="20")
    ap.add_argument("--preset", default="veryfast")
    args = ap.parse_args()

    timeline = json.load(open(os.path.join(args.work, "timeline.json"), encoding="utf-8"))
    total = timeline["total"]
    fade = max(0.0, total - 1.6)
    portrait = os.path.join(args.assets, "portrait.png")
    background = os.path.join(args.assets, "bg.png")
    fonts = os.path.join(args.assets, "fonts")
    audio = os.path.join(args.work, "audio.wav")
    ass = os.path.join(args.work, "captions.ass")
    for path in (portrait, background, fonts, audio, ass):
        if not os.path.exists(path):
            raise SystemExit("missing input: %s" % path)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)

    graph = (
        "[0:v]scale=580:720:force_original_aspect_ratio=increase,crop=580:720,"
        "zoompan=z='min(1+0.00030*in,1.07)':d=1:s=580x720:fps=25,setsar=1[p];"
        "[1:v]scale=1280:720[bg];"
        "[bg][p]overlay=700:0[v0];"
        "[v0]ass=%s:fontsdir=%s[v]" % (ass, fonts)
    )
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-loop", "1", "-i", portrait,
        "-loop", "1", "-i", background,
        "-i", audio,
        "-filter_complex", graph,
        "-map", "[v]", "-map", "2:a",
        "-c:v", "libx264", "-crf", args.crf, "-preset", args.preset,
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
        "-af", "afade=t=out:st=%.2f:d=1.6" % fade,
        "-t", "%.2f" % total, "-movflags", "+faststart", args.out,
    ]
    print("running: %s" % " ".join(cmd), flush=True)
    result = subprocess.run(cmd)
    if result.returncode != 0:
        raise SystemExit("ffmpeg failed")
    size = os.path.getsize(args.out)
    print("wrote %s (%.1f MB, %.1fs)" % (args.out, size / 1e6, total))


if __name__ == "__main__":
    main()
