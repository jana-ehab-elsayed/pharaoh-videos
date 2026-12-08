#!/usr/bin/env python3
"""Synthesize one audio file per scene with edge-tts and keep sentence timings.

Writes <work>/scene_NN.mp3 and <work>/scene_NN.json ([[offset,duration,text],...],
offsets in 100-nanosecond ticks). Existing pairs are reused, so re-runs are cheap.
Exit code is non-zero if any scene could not be synthesized.
"""
import argparse, asyncio, json, os, sys
import edge_tts

RETRIES = 6
SLEEP = 3.0
MIN_AUDIO_BYTES = 3000


async def synth_scene(idx, text, voice, rate, work):
    mp3 = os.path.join(work, "scene_%02d.mp3" % idx)
    js = os.path.join(work, "scene_%02d.json" % idx)
    for attempt in range(RETRIES):
        try:
            communicate = edge_tts.Communicate(text, voice, rate=rate)
            buf = bytearray()
            bounds = []
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    buf += chunk["data"]
                elif chunk["type"] == "SentenceBoundary":
                    bounds.append([chunk["offset"], chunk["duration"], chunk["text"]])
            if len(buf) > MIN_AUDIO_BYTES and bounds:
                with open(mp3, "wb") as fh:
                    fh.write(buf)
                with open(js, "w", encoding="utf-8") as fh:
                    json.dump(bounds, fh, ensure_ascii=False)
                print("scene %02d ok (%d bytes, %d sentences)" % (idx, len(buf), len(bounds)), flush=True)
                return True
            print("scene %02d incomplete (%d bytes, %d sentences)" % (idx, len(buf), len(bounds)), flush=True)
        except Exception as exc:  # the service drops connections under load
            print("scene %02d retry %d: %s" % (idx, attempt + 1, type(exc).__name__), flush=True)
        await asyncio.sleep(SLEEP)
    print("scene %02d FAILED" % idx, flush=True)
    return False


async def run(args):
    with open(args.scenes, encoding="utf-8") as fh:
        scenes = json.load(fh)
    os.makedirs(args.work, exist_ok=True)
    pending = []
    for idx, scene in enumerate(scenes):
        mp3 = os.path.join(args.work, "scene_%02d.mp3" % idx)
        js = os.path.join(args.work, "scene_%02d.json" % idx)
        if os.path.exists(mp3) and os.path.exists(js):
            print("scene %02d cached" % idx, flush=True)
            continue
        pending.append((idx, scene["text"]))
    if pending:
        sem = asyncio.Semaphore(args.concurrency)

        async def worker(idx, text):
            async with sem:
                return await synth_scene(idx, text, args.voice, args.rate, args.work)

        await asyncio.gather(*[worker(i, t) for i, t in pending])
    missing = [i for i in range(len(scenes))
               if not (os.path.exists(os.path.join(args.work, "scene_%02d.mp3" % i))
                       and os.path.exists(os.path.join(args.work, "scene_%02d.json" % i)))]
    if missing:
        print("missing scenes: %s" % missing, flush=True)
        return 1
    print("all %d scenes ready" % len(scenes), flush=True)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes", default="scenes.json")
    ap.add_argument("--work", default="work")
    ap.add_argument("--voice", default=os.environ.get("VOICE", "ar-EG-ShakirNeural"))
    ap.add_argument("--rate", default=os.environ.get("RATE", "-6%"))
    ap.add_argument("--concurrency", type=int, default=int(os.environ.get("TTS_CONCURRENCY", "4")))
    args = ap.parse_args()
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
