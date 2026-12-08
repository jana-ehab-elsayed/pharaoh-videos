#!/usr/bin/env python3
"""Render the final mp4: portrait panel + slow zoom, background, burned-in ASS, audio.

The picture moves now. Every scene gets its own gentle camera move, alternating in and out from
scene to scene, so a scene is no longer a frozen still, and scenes are joined by a short soft
dim that marks the change.

Why a dim and not a picture-on-picture crossfade: the picture is the same portrait in every
scene, so a real crossfade between two framings of it ghosts the face (two half-transparent
faces on screen at once, which looks like a fault). The framing therefore stays continuous from
one scene into the next, and the transition only has to mark the change: a short dim does that
without losing the face or making the picture jump.

Each scene is rendered for exactly its own share of the narration, so the finished video is
exactly as long as the audio track and no caption or word of audio moves. The captions, the
audio and the poster step are untouched.
"""
import argparse, json, os, subprocess

FPS = 25
DIP = 0.08                  # how far the picture dims at a scene change, in eq brightness units
BG_ZOOM = (1.00, 1.05)      # the background breathes a little; it is mostly flat, so keep it soft
PANEL_ZOOM = (1.02, 1.09)   # the portrait panel is the picture that moves


def duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
        capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit("ffprobe failed on %s" % path)
    return float(out.stdout.strip())


def scene_lengths(starts, total):
    """Real scene durations, exactly the ones the audio and the captions were built from."""
    return [starts[i + 1] - starts[i] for i in range(len(starts) - 1)] + [total - starts[-1]]


def zoom_expr(frames, span, forward):
    # `on` is the output frame count of the zoompan; stay inside [lo, hi] either way.
    lo, hi = span
    if forward:
        return "min(%.4f,%.4f+%.4f*(on-1)/%d)" % (hi, lo, hi - lo, frames)
    return "max(%.4f,%.4f-%.4f*(on-1)/%d)" % (lo, hi, hi - lo, frames)


def dim_filter(index, count, length, half):
    """Half the transition at each end of a scene, none at the very start or the very end."""
    if half <= 0 or count < 2:
        return ""
    edges = []
    if index > 0:
        edges.append("t")
    if index < count - 1:
        edges.append("(%.3f-t)" % length)
    if not edges:
        return ""
    nearest = "min(%s)" % ",".join(edges) if len(edges) > 1 else edges[0]
    return ",eq=brightness='-%.2f*max(0,1-%s/%.3f)':eval=frame" % (DIP, nearest, half)


def build_graph(durs, half, ass, fonts):
    """One filter graph: a moving picture per scene, the dim between them, then the captions."""
    count = len(durs)
    parts, labels = [], []
    for i, d in enumerate(durs):
        frames = max(2, int(round(d * FPS)))
        length = frames / float(FPS)
        forward = i % 2 == 0
        parts.append(
            "[0:v]scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,"
            "zoompan=z='%s':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':d=%d:s=1280x720:fps=%d,"
            "format=yuv420p,settb=AVTB[b%d]"
            % (zoom_expr(frames, BG_ZOOM, forward), frames, FPS, i))
        parts.append(
            "[1:v]scale=580:720:force_original_aspect_ratio=increase,crop=580:720,"
            "zoompan=z='%s':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':d=%d:s=580x720:fps=%d,"
            "format=yuv420p,settb=AVTB[p%d]"
            % (zoom_expr(frames, PANEL_ZOOM, forward), frames, FPS, i))
        parts.append("[b%d][p%d]overlay=700:0%s,format=yuv420p,settb=AVTB[s%d]"
                     % (i, i, dim_filter(i, count, length, half), i))
        labels.append("[s%d]" % i)

    if count > 1:
        parts.append("%sconcat=n=%d:v=1:a=0[c]" % ("".join(labels), count))
        last = "[c]"
    else:
        last = labels[0]

    parts.append("%sass=%s:fontsdir=%s,format=yuv420p[v]" % (last, ass, fonts))
    return ";".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="work")
    ap.add_argument("--assets", default="assets")
    ap.add_argument("--out", default="out/video.mp4")
    ap.add_argument("--crf", default="20")
    ap.add_argument("--preset", default="veryfast")
    ap.add_argument("--fade", type=float, default=0.5, help="total length of the transition")
    args = ap.parse_args()

    timeline = json.load(open(os.path.join(args.work, "timeline.json"), encoding="utf-8"))
    total = timeline["total"]
    starts = timeline.get("starts") or [0.0]
    fade_out = max(0.0, total - 1.6)
    portrait = os.path.join(args.assets, "portrait.png")
    background = os.path.join(args.assets, "bg.png")
    fonts = os.path.join(args.assets, "fonts")
    audio = os.path.join(args.work, "audio.wav")
    ass = os.path.join(args.work, "captions.ass")
    for path in (portrait, background, fonts, audio, ass):
        if not os.path.exists(path):
            raise SystemExit("missing input: %s" % path)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)

    durs = scene_lengths([float(s) for s in starts], total)
    half = min(args.fade / 2, min(durs) / 4) if len(durs) > 1 else 0.0
    graph = build_graph(durs, half, ass, fonts)

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-i", background,
        "-i", portrait,
        "-i", audio,
        "-filter_complex", graph,
        "-map", "[v]", "-map", "2:a",
        "-c:v", "libx264", "-crf", args.crf, "-preset", args.preset,
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
        "-af", "afade=t=out:st=%.2f:d=1.6" % fade_out,
        "-t", "%.2f" % total, "-movflags", "+faststart", args.out,
    ]
    print("running: %s" % " ".join(cmd), flush=True)
    result = subprocess.run(cmd)
    if result.returncode != 0:
        raise SystemExit("ffmpeg failed")
    size = os.path.getsize(args.out)
    print("wrote %s (%.1f MB, %.1fs, %d scenes, transition %.2fs)"
          % (args.out, size / 1e6, total, len(durs), half * 2))
    if abs(duration(args.out) - total) > 0.15:
        raise SystemExit("duration drifted: %.2fs against %.2fs" % (duration(args.out), total))


if __name__ == "__main__":
    main()
