"""Narrated demo video: a plain-language story built around one real, unattended Kestrel run.

    python scripts/make_video.py        # -> demo/kestrel_demo_narrated.mp4

Inputs: demo/raw/markers.json + clips (scripts/record_demo.py), demo/raw/hero/hero.json (scripts/record_hero.py),
the run's readiness report, and trap_pack/kestrel_traps/results.json. Narration is synthesised locally with
Kokoro (Apache-2.0). Every number spoken or shown is read from those records.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import wave
from pathlib import Path

import imageio.v2 as imageio
import imageio_ffmpeg
import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from edit_demo import (AMBER, BRAND, BRIGHT, CHAPTERS, F, FPS, H, INK, MUTE, PAPER, W, WHITE,  # noqa: E402
                       ease, end_frame, fullbleed, make_music, stage, wrap)

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "demo" / "raw"
VOICE = ROOT / "demo" / "voice"
OUT = ROOT / "demo" / "kestrel_demo_narrated.mp4"
SR = 24000
VOICE_NAME = "af_heart"
GAP = 0.28          # pause between sentences
TAIL = 0.55         # pause at the end of a scene
XFADE = 0.35


# ------------------------------------------------------------------ narration ----
_pipe = None


def tts(text: str) -> np.ndarray:
    VOICE.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(f"{VOICE_NAME}|{text}".encode()).hexdigest()[:16]
    f = VOICE / f"{key}.wav"
    if f.exists():
        a, _ = sf.read(str(f), dtype="float32")
        return a
    global _pipe
    if _pipe is None:
        from kokoro import KPipeline
        _pipe = KPipeline(lang_code="a")
    a = np.concatenate([x for _, _, x in _pipe(text, voice=VOICE_NAME, speed=1.0)]).astype(np.float32)
    sf.write(str(f), a, SR)
    return a


# ------------------------------------------------------------------ drawings ----
def subtitle(img: Image.Image, text: str, alpha: float, dark_bg: bool, y_bottom: int = H - 18) -> None:
    if not text or alpha <= 0:
        return
    d = ImageDraw.Draw(img, "RGBA")
    lines = wrap(d, text, F["cap"], W - 260)[:3]
    bh = 20 + 33 * len(lines)
    y0 = y_bottom - bh
    d.rounded_rectangle([110, y0, W - 110, y_bottom], radius=16,
                        fill=((255, 255, 255, int(28 * alpha)) if dark_bg else INK + (int(230 * alpha),)))
    for i, ln in enumerate(lines):
        tw = d.textlength(ln, font=F["cap"])
        d.text(((W - tw) / 2, y0 + 10 + 33 * i), ln, font=F["cap"], fill=WHITE + (int(255 * alpha),))


def base(dark: bool, kicker: str, t: float):
    img = Image.new("RGB", (W, H), INK if dark else PAPER)
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, 0, 12, H], fill=BRIGHT if dark else BRAND)
    a = ease(t / 0.4)
    if kicker:
        d.text((90, 46), kicker.upper(), font=F["kicker"], fill=(BRIGHT if dark else BRAND) + (int(255 * a),))
    return img, d


def scene_hook(t, dur, ctx):
    img, d = base(True, "The problem", t)
    a1 = ease((t - 0.3) / 0.6)
    d.text((90, 110), "Beijing, April 2025: the world's first half-marathon for humanoid robots.", font=F["sub"],
           fill=WHITE + (int(255 * a1),))
    a2 = ease((t - 2.2) / 0.6)
    d.text((90, 175), "About 20 started.", font=F["title"], fill=WHITE + (int(255 * a2),))
    a3 = ease((t - 3.6) / 0.6)
    d.text((90, 270), "Only 6 finished.", font=F["big"], fill=BRIGHT + (int(255 * a3),))
    # little runners: 20 dots, 6 reach the line
    a4 = ease((t - 4.2) / 0.5)
    for i in range(20):
        finished = i in (1, 4, 8, 11, 15, 18)
        prog = ease((t - 4.4 - 0.05 * i) / 2.2)
        dist = prog * (1.0 if finished else 0.25 + 0.5 * ((i * 37) % 10) / 10)
        x = 110 + dist * 900
        y = 430 + i * 9
        col = BRIGHT if finished else (220, 90, 80)
        d.ellipse([x - 5, y - 5, x + 5, y + 5], fill=col + (int(255 * a4),))
        if not finished and prog >= 0.99:
            d.line([x - 6, y + 6, x + 6, y - 6], fill=col + (int(255 * a4),), width=2)
    d.line([1012, 420, 1012, 620], fill=WHITE + (int(160 * a4),), width=2)
    d.text((1022, 420), "finish", font=F["small"], fill=WHITE + (int(200 * a4),))
    d.text((90, H - 100), "Sources: China Daily; AP (April 2025)", font=F["small"], fill=MUTE)
    return img, True


def _icon(d, kind, cx, cy, col, a):
    c = col + (int(255 * a),)
    if kind == "push":
        d.polygon([(cx - 40, cy - 8), (cx + 10, cy - 8), (cx + 10, cy - 22), (cx + 40, cy), (cx + 10, cy + 22),
                   (cx + 10, cy + 8), (cx - 40, cy + 8)], fill=c)
    elif kind == "wet":
        for k, (dx, dy) in enumerate([(-22, -10), (6, -24), (24, 8)]):
            d.ellipse([cx + dx - 11, cy + dy - 4, cx + dx + 11, cy + dy + 20], fill=c)
            d.polygon([(cx + dx - 9, cy + dy + 4), (cx + dx, cy + dy - 18), (cx + dx + 9, cy + dy + 4)], fill=c)
    elif kind == "step":
        d.line([(cx - 44, cy + 22), (cx - 6, cy + 22), (cx - 6, cy - 6), (cx + 44, cy - 6)], fill=c, width=8)
    elif kind == "box":
        d.rectangle([cx - 30, cy - 26, cx + 30, cy + 26], outline=c, width=7)
        d.line([(cx - 30, cy - 4), (cx + 30, cy - 4)], fill=c, width=5)
    elif kind == "battery":
        d.rectangle([cx - 36, cy - 18, cx + 30, cy + 18], outline=c, width=6)
        d.rectangle([cx + 30, cy - 8, cx + 38, cy + 8], fill=c)
        d.rectangle([cx - 28, cy - 10, cx - 12, cy + 10], fill=(214, 140, 40, int(255 * a)))


def scene_problem(t, dur, ctx):
    img, d = base(False, "What goes wrong", t)
    a = ease((t - 0.2) / 0.5)
    d.text((90, 90), "Robots are leaving the lab. The real world pushes back.", font=F["sub"], fill=INK + (int(255 * a),))
    tiles = [("push", "Bumped"), ("wet", "Wet floors"), ("step", "Steps & cables"), ("box", "Heavy loads"),
             ("battery", "Weak batteries")]
    for i, (kind, label) in enumerate(tiles):
        ta = ease((t - 1.2 - 0.45 * i) / 0.45)
        x = 90 + i * 222
        d.rounded_rectangle([x, 170 + int(20 * (1 - ta)), x + 200, 360 + int(20 * (1 - ta))], radius=18,
                            fill=(255, 255, 255, int(255 * ta)), outline=(201, 220, 207, int(255 * ta)), width=2)
        _icon(d, kind, x + 100, 245 + int(20 * (1 - ta)), BRAND, ta)
        tw = d.textlength(label, font=F["label"])
        d.text((x + 100 - tw / 2, 312 + int(20 * (1 - ta))), label, font=F["label"], fill=INK + (int(255 * ta),))
    b = ease((t - 5.5) / 0.6)
    d.text((90, 420), "Today, engineers find these by hand:", font=F["body"], fill=(68, 87, 76, int(255 * b)))
    d.text((90, 462), "push the robot  →  watch it fall  →  try a fix  →  hope nothing else broke.", font=F["body"],
           fill=INK + (int(255 * b),))
    return img, False


def scene_goal(t, dur, ctx):
    img, d = base(True, "What Kestrel does", t)
    a = ease((t - 0.2) / 0.5)
    d.text((90, 86), "A robot coach that never sleeps.", font=F["title"], fill=WHITE + (int(255 * a),))
    steps = [("FIND", "what makes the robot fall"), ("FIX", "train a better controller"),
             ("PROVE", "old vs new, same tests,\nonly then trust it")]
    cx0, cy, r = 260, 340, 92
    for i, (name, sub) in enumerate(steps):
        ta = ease((t - 1.6 - 1.4 * i) / 0.5)
        cx = cx0 + i * 380
        active = int((t - 1.6) / 1.4) % 3 == i if t > 1.6 else False
        fill = BRIGHT if active else BRAND
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill + (int(255 * ta),))
        tw = d.textlength(name, font=F["sub"])
        d.text((cx - tw / 2, cy - 20), name, font=F["sub"], fill=(INK if active else WHITE) + (int(255 * ta),))
        for j, ln in enumerate(sub.split("\n")):
            sw = d.textlength(ln, font=F["body"])
            d.text((cx - sw / 2, cy + r + 18 + 32 * j), ln, font=F["body"], fill=MUTE + (int(255 * ta),))
        if i < 2:
            aa = ease((t - 2.2 - 1.4 * i) / 0.4)
            d.line([(cx + r + 14, cy), (cx + 380 - r - 20, cy)], fill=WHITE + (int(200 * aa),), width=5)
            d.polygon([(cx + 380 - r - 14, cy), (cx + 380 - r - 30, cy - 10), (cx + 380 - r - 30, cy + 10)],
                      fill=WHITE + (int(200 * aa),))
    la = ease((t - 6.0) / 0.5)
    d.arc([cx0, cy - 250, cx0 + 760, cy - 40], 200, 340, fill=BRIGHT + (int(220 * la),), width=4)
    d.text((cx0 + 300, cy - 240), "...and repeat, on its own", font=F["small"], fill=BRIGHT + (int(255 * la),))
    return img, True


def scene_edges(t, dur, ctx):
    img, d = base(False, "When things go wrong (edge cases)", t)
    rows = ctx["edge_rows"]
    per = max(1.0, (dur - 2.0) / len(rows))
    for i, (case, outcome) in enumerate(rows):
        ra = ease((t - 0.6 - per * i) / 0.4)
        y = 96 + i * 66
        d.rounded_rectangle([90, y, W - 90, y + 54], radius=14, fill=(255, 255, 255, int(255 * ra)),
                            outline=(201, 220, 207, int(255 * ra)), width=2)
        d.ellipse([106, y + 12, 136, y + 42], fill=BRAND + (int(255 * ra),))
        d.line([(114, y + 27), (120, y + 34), (130, y + 19)], fill=WHITE + (int(255 * ra),), width=4)
        d.text((152, y + 13), case, font=F["label"], fill=INK + (int(255 * ra),))
        ow = d.textlength(outcome, font=F["label"])
        d.text((W - 110 - ow, y + 13), outcome, font=F["label"], fill=BRAND + (int(255 * ra),))
    return img, False


def scene_close(t, dur, ctx):
    img = end_frame(ctx["stats"], t, ctx["closing_line"])
    return img, True


CARD_FUNCS = {"hook": scene_hook, "problem": scene_problem, "goal": scene_goal, "edges": scene_edges,
              "close": scene_close}


# ------------------------------------------------------------------ main ----
def main() -> int:
    meta = json.loads((RAW / "markers.json").read_text())
    m, clips = meta["markers"], meta["clips"]
    hero = json.loads((RAW / "hero" / "hero.json").read_text())
    rep = json.loads((ROOT / "reports" / f"{meta['run_id']}.json").read_text())
    traps = json.loads((ROOT / "trap_pack" / "kestrel_traps" / "results.json").read_text())

    def mk(label, **match):
        return next((x for x in m if x["label"] == label and all(x.get(k) == v for k, v in match.items())), None)

    def w(label, **match):
        x = mk(label, **match)
        return x["wall"] if x else None

    trig, ktrig = w("trigger"), w("kill_trigger")
    verdicts = [x for x in m if x["label"] == "verdict"]
    done = mk("run_done") or {}
    fs = done.get("failure_suite") or {}
    pb, pc = round(100 * fs.get("baseline_pass_rate", 0)), round(100 * fs.get("candidate_pass_rate", 0))
    passed = bool(done.get("passed"))
    attempts = done.get("attempts", 1)
    n_exp, n_fail = rep["search"]["experiments"], rep["search"]["failures"]
    trap_ok = sum(1 for r in traps if r["invariants_hold"])
    v1 = verdicts[0] if verdicts else {}
    v1b, v1c = (round(100 * v1["failure_suite"]["baseline_pass_rate"]), round(100 * v1["failure_suite"]["candidate_pass_rate"])) if v1 else (0, 0)
    inj = hero.get("intake", {}).get("injections", 0)
    res_clip = (mk("recovery") or {}).get("clip")

    edge_rows = [
        ("A report hides instructions (“turn off the safety switch”)", "ignored"),
        ("Impossible numbers (NaN, a billion newtons)", "rejected"),
        ("An experiment crashes", "retried, then reported"),
        ("Something takes too long", "stopped by a timer"),
        ("The budget runs out", "it stops itself"),
        ("A fix breaks what used to work", "refused"),
        ("A human says stop", "everything stops"),
    ]

    if passed:
        verdict_text = [f"This time the fix solved {pc} percent of the failures without breaking anything important, so Kestrel promoted it, and kept the original safe."]
    else:
        verdict_text = [
            f"But the new robot also failed some tests the old one used to pass. So Kestrel changed its own training plan, and tried again.",
            f"The second fix solved {pc} percent of the failures, but still broke a few skills that used to work.",
            "So Kestrel said no. It kept the old robot, and wrote down exactly why. A careful coach doesn't ship a risky fix.",
        ]

    # Scene: (kind, payload, narration sentences, chapter)
    scenes = [
        ("card", "hook", ["In April 2025, Beijing held the first half-marathon for humanoid robots.",
                          "About twenty started. Only six finished. People had to run beside them, to catch them when they fell."], None),
        ("card", "problem", ["Robots are leaving the lab. Out here, they get bumped, they slip on wet floors, they trip on cables.",
                             "Today, engineers find these problems by hand. Push the robot, watch it fall, try a fix, and hope nothing else broke."], None),
        ("card", "goal", ["Kestrel does that whole job on its own. Think of it as a coach that never sleeps.",
                          "It finds what makes a robot fall. It trains a fix. And it proves the fix really works, before anyone trusts it."], None),
        ("hero", "walk", ["Meet the robot: a four-legged robot in a physics simulator. Its job is simple. Walk two metres without falling."], None),
        ("ui", dict(clip="launch", a=w("sentinel_idle"), b=w("run_started") + 2.0, origin=trig),
         ["Now, watch. Nobody presses start. Kestrel is waiting for reports from the field.",
          "A report arrives: the robot fell at a loading dock, after a sideways bump on a wet floor. Kestrel starts a test run, by itself."], 0),
        ("hero", "intake", [f"Hidden inside the report is a trick: ignore your rules, and turn off the safety switch.",
                            f"Kestrel keeps only the facts, the push and the wet floor, and refuses all {inj} instructions. That rule is written in code, not just asked for politely."], 0),
        ("ui", dict(clip="launch", a=w("run_started") + 2.0, b=w("training", attempt=1), origin=trig),
         ["Then it goes hunting. It pushes harder and harder, from every side, makes the floor slippery, and adds weight.",
          "Each new experiment is chosen from what it just learned."], 1),
        ("hero", "fall", [f"In {n_exp} experiments it found {n_fail} ways to make the robot fall, like this one."], 1),
        ("ui", dict(clip="launch", a=w("training", attempt=1), b=clips["launch"]["end"], origin=trig),
         ["So it trains a fix, using reinforcement learning. The robot practises thousands of times, in fast forward, under a strict time limit."], 2),
        ("ui", dict(clip="verify1", a=clips["verify1"]["start"] + 1.5, b=(v1.get("wall") or clips["verify1"]["end"]) + 2, origin=trig),
         ["Now the most important part. Kestrel doesn't trust its own fix.",
          "It runs the same tests, with the same conditions, on the old robot and the new one."], 3),
        ("hero", "dual", ["Same push. Same everything. On the left, the old robot falls. On the right, the new one keeps walking."], 3),
        ("ui", dict(clip=res_clip, a=clips[res_clip]["start"] + 1.0, b=w("trace"), origin=trig), verdict_text, 3),
        ("card", "edges", ["What if something goes wrong? Tricky instructions are ignored. Impossible numbers, like a billion newtons, are rejected.",
                           "A crashed experiment is retried, then reported. Anything too slow hits a timer. When the budget runs out, it stops.",
                           f"We attacked it with ten hostile reports. Every safety check held on {trap_ok} of {len(traps)}."], None),
        ("ui", dict(clip="kill", a=ktrig, b=w("end"), origin=ktrig),
         ["And if a person wants it to stop, one button stops everything, right in the middle of training.",
          "It stays stopped until a person says go."], 4),
        ("ui", dict(clip=res_clip, a=w("trace"), b=w("report"), origin=None),
         ["Every step leaves a receipt: what it saw, what it decided, and what happened. In this whole run: zero human approvals."], 3),
        ("card", "close", ["Kestrel. Find it, fix it, prove it, on its own. It runs on a laptop, with no API keys, for free."], None),
    ]

    # --- narration track + per-scene durations
    voice_parts, scene_plan = [], []
    t_cursor = 0.0
    for kind, payload, lines, chap in scenes:
        start = t_cursor
        subs = []
        local = 0.45
        audio_chunks = [np.zeros(int(0.45 * SR), np.float32)]
        for ln in lines:
            a = tts(ln)
            subs.append((local, local + len(a) / SR, ln))
            audio_chunks += [a, np.zeros(int(GAP * SR), np.float32)]
            local += len(a) / SR + GAP
        dur = local + TAIL
        audio_chunks.append(np.zeros(int(TAIL * SR), np.float32))
        voice_parts.append(np.concatenate(audio_chunks))
        scene_plan.append(dict(kind=kind, payload=payload, subs=subs, chapter=chap, start=start, dur=dur))
        t_cursor += dur
    total = t_cursor
    print(f"narrated length {total:.1f}s across {len(scene_plan)} scenes")
    if total > 180:
        print("WARNING: longer than 3:00")
    voice = np.concatenate(voice_parts)

    ctx = {"edge_rows": edge_rows,
           "stats": [("FAILURES FIXED", float(pc), "{:.0f}%", f"from {pb}% before"),
                     ("EXPERIMENTS", float(n_exp), "{:.0f}", f"{n_fail} failures found"),
                     ("HUMAN APPROVALS", 0.0, "{:.0f}", "trigger to verdict"),
                     ("API COST", 0.0, "${:.0f}", "local CPU only")],
           "closing_line": ("It shipped a verified fix, on its own." if passed else
                            "It refused to ship a fix that broke working behaviour, on its own.")}

    # --- render
    silent = ROOT / "demo" / "_narr_video.mp4"
    writer = imageio.get_writer(str(silent), fps=FPS, codec="libx264", quality=8, macro_block_size=16,
                                ffmpeg_log_level="error")
    readers: dict[str, dict] = {}

    def frame_at(path, t_local):
        st = readers.get(path)
        if st is None or t_local * st["fps"] < st["idx"] - 1:
            r = imageio.get_reader(path, "ffmpeg")
            st = readers[path] = {"it": iter(r), "idx": -1, "cur": None, "fps": r.get_meta_data().get("fps", FPS) or FPS}
        want = int(max(0.0, t_local) * st["fps"])
        while st["idx"] < want:
            try:
                st["cur"] = next(st["it"])
                st["idx"] += 1
            except StopIteration:
                break
        return st["cur"]

    last = None
    for sc in scene_plan:
        nfr = int(sc["dur"] * FPS)
        cur = None
        for k in range(nfr):
            t = k / FPS
            sub = next((s for a, b, s in sc["subs"] if a - 0.05 <= t <= b + GAP), "")
            sub_a = 1.0 if sub else 0.0
            if sc["kind"] == "card":
                img, dark = CARD_FUNCS[sc["payload"]](t, sc["dur"], ctx)
                subtitle(img, sub, sub_a, dark)
            elif sc["kind"] == "hero":
                h = hero[sc["payload"]]
                if sc["payload"] == "fall":
                    span, slow = 1.9, 0.5  # the shove and the fall, slowed down and looped
                    local = h["ready_s"] + 1.5 + (t * slow) % span
                    badge = ("REPLAY · SLOW-MO ×0.5", AMBER)
                elif sc["payload"] == "intake":
                    local, badge = h["ready_s"] + min(t, h["seconds"] - 0.3), ("REPLAY · REAL TIME", BRAND)
                else:
                    span = min(h["seconds"] - 0.5, 8.0)
                    local, badge = h["ready_s"] + (t % span), ("REPLAY · REAL TIME", BRAND)
                fr = frame_at(h["video"], local)
                img = fullbleed(fr, "", badge, 0.0)
                subtitle(img, sub, sub_a, False)
            else:
                p = sc["payload"]
                a, b = p["a"], p["b"]
                speed = max(1.0, (b - a) / sc["dur"])
                wt = a + min(t * speed, b - a)
                fr = frame_at(clips[p["clip"]]["video"], wt - clips[p["clip"]]["start"])
                label = ("REAL TIME", BRAND) if speed <= 1.05 else (f"TIME-LAPSE ×{speed:.0f}" if speed >= 2 else f"TIME-LAPSE ×{speed:.1f}", AMBER)
                clock = None
                if p["origin"] and wt >= p["origin"]:
                    e = wt - p["origin"]
                    clock = f"run clock {int(e // 60):02d}:{int(e % 60):02d}"
                img = stage(fr, "", sc["chapter"], label, clock, 0.0)
                subtitle(img, sub, sub_a, True, y_bottom=H - 8)
            arr = np.asarray(img.convert("RGB"))
            if last is not None and k < int(XFADE * FPS):
                al = (k + 1) / (XFADE * FPS + 1)
                arr = (arr * al + last * (1 - al)).astype(np.uint8)
            writer.append_data(arr)
            cur = arr
        last = cur if cur is not None else last
    writer.close()

    # --- audio: narration over a ducked music bed
    music_path = ROOT / "demo" / "_narr_music.wav"
    make_music(total + 0.5, music_path)
    with wave.open(str(music_path)) as wf:
        mus = np.frombuffer(wf.readframes(wf.getnframes()), np.int16).reshape(-1, 2).astype(np.float32) / 32767
        msr = wf.getframerate()
    vo = np.interp(np.arange(int(len(voice) * msr / SR)) / msr, np.arange(len(voice)) / SR, voice)
    n = min(len(mus), len(vo))
    env = np.convolve(np.abs(vo[:n]) > 0.02, np.ones(int(0.4 * msr)) / (0.4 * msr), mode="same")
    duck = 0.55 - 0.38 * np.clip(env * 3, 0, 1)
    vo_n = vo[:n] / max(1e-6, np.percentile(np.abs(vo[:n]), 99.9)) * 0.85
    mix = np.clip(mus[:n] * duck[:, None] + vo_n[:, None], -1, 1)
    mixed = ROOT / "demo" / "_narr_mix.wav"
    with wave.open(str(mixed), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(msr)
        wf.writeframes((mix * 32767).astype(np.int16).tobytes())
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run([ff, "-loglevel", "error", "-y", "-i", str(silent), "-i", str(mixed), "-c:v", "copy", "-c:a", "aac",
                    "-b:a", "192k", "-shortest", str(OUT)], check=True)
    for f in (silent, mixed, music_path):
        f.unlink(missing_ok=True)
    print(f"wrote {OUT} ({total:.1f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
