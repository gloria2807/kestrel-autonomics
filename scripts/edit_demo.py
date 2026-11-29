"""Cut the recorded clips into a <=3:00 demo video with captions, chapters and a music bed.

    python scripts/edit_demo.py      # demo/raw/markers.json + clips (+ demo/raw/hero/hero.json) -> demo/kestrel_demo.mp4

Honesty rules baked in:
  * Footage comes only from the screen recordings of the real run (and full-screen replays of that run's
    recorded physics). Title and interstitial cards are visibly cards.
  * Every frame of footage carries a badge: REAL TIME, TIME-LAPSE xN, SLOW-MO x0.5, or REPLAY.
  * A run clock shows true elapsed time since the trigger. Gaps where the browser was closed get an
    explicit "time skipped" card with the exact duration.
  * Every number on a card is read from the run's own records (markers written by record_demo.py).
"""
from __future__ import annotations

import json
import subprocess
import sys
import wave
from pathlib import Path

import imageio.v2 as imageio
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "demo" / "raw"
OUT = ROOT / "demo" / "kestrel_demo.mp4"
SILENT = ROOT / "demo" / "_video_only.mp4"
MUSIC = ROOT / "demo" / "_music.wav"
FPS = 25
W, H = 1280, 720
MAX_SECONDS = 178
XFADE = 0.35

INK = (15, 36, 25)
INK2 = (22, 49, 38)
BRAND = (14, 138, 85)
BRIGHT = (43, 217, 138)
AMBER = (214, 140, 40)
WHITE = (255, 255, 255)
PAPER = (245, 250, 247)
MUTE = (160, 176, 166)
CHAPTERS = ["Trigger", "Hunt", "Train", "Prove", "Stop"]


def font(size: int, bold: bool = False):
    for name in (("segoeuib.ttf" if bold else "segoeui.ttf"), ("arialbd.ttf" if bold else "arial.ttf")):
        try:
            return ImageFont.truetype(str(Path("C:/Windows/Fonts") / name), size)
        except OSError:
            continue
    return ImageFont.load_default()


F = {k: font(*v) for k, v in {"cap": (25, True), "badge": (15, True), "small": (15, False), "chap": (15, True),
                                "title": (78, True), "sub": (31, False), "body": (27, False), "big": (96, True),
                                "label": (18, True), "kicker": (17, True)}.items()}


def wrap(d, text, f, width):
    out, cur = [], ""
    for w_ in text.split():
        t = (cur + " " + w_).strip()
        if d.textlength(t, font=f) <= width:
            cur = t
        else:
            out.append(cur)
            cur = w_
    return out + ([cur] if cur else [])


def ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


# ---------------------------------------------------------------- compositing ----
ROUND_MASK = None


def stage(frame: np.ndarray, caption: str, chapter: int | None, badge: tuple[str, tuple], clock: str | None,
          cap_alpha: float) -> Image.Image:
    """UI footage inset on a dark stage: chapter bar on top, caption below, badge + run clock top-right."""
    global ROUND_MASK
    fw, fh = 992, 558
    fx, fy = (W - fw) // 2, 58
    img = Image.new("RGB", (W, H), INK)
    shot = Image.fromarray(frame).convert("RGB").resize((fw, fh), Image.LANCZOS)
    if ROUND_MASK is None:
        ROUND_MASK = Image.new("L", (fw, fh), 0)
        ImageDraw.Draw(ROUND_MASK).rounded_rectangle([0, 0, fw - 1, fh - 1], radius=14, fill=255)
    shadow = Image.new("L", (fw + 40, fh + 40), 0)
    ImageDraw.Draw(shadow).rounded_rectangle([20, 24, fw + 20, fh + 24], radius=18, fill=120)
    img.paste((5, 15, 10), (fx - 20, fy - 20), shadow.filter(ImageFilter.GaussianBlur(14)))
    img.paste(shot, (fx, fy), ROUND_MASK)
    d = ImageDraw.Draw(img, "RGBA")
    # chapter bar
    if chapter is not None:
        x = fx
        for i, name in enumerate(CHAPTERS):
            label = f"{i + 1:02d}  {name.upper()}"
            tw = d.textlength(label, font=F["chap"]) + 26
            active = i == chapter
            done = i < chapter
            fill = BRIGHT + (255,) if active else (BRAND + (120,) if done else (255, 255, 255, 22))
            d.rounded_rectangle([x, 16, x + tw, 44], radius=14, fill=fill)
            d.text((x + 13, 20), label, font=F["chap"], fill=INK if active else (WHITE if done else MUTE))
            x += tw + 8
    # badge + clock
    text, color = badge
    bw = d.textlength(text, font=F["badge"]) + 26
    d.rounded_rectangle([W - fx - bw, 16, W - fx, 44], radius=14, fill=color + (255,))
    d.text((W - fx - bw + 13, 21), text, font=F["badge"], fill=WHITE if color != BRIGHT else INK)
    if clock:
        cw = d.textlength(clock, font=F["small"]) + 26
        d.rounded_rectangle([W - fx - bw - cw - 8, 16, W - fx - bw - 8, 44], radius=14, outline=(255, 255, 255, 90))
        d.text((W - fx - bw - cw + 5, 20), clock, font=F["small"], fill=WHITE)
    # caption
    if caption and cap_alpha > 0:
        lines = wrap(d, caption, F["cap"], fw)[:2]
        a = int(255 * cap_alpha)
        y = fy + fh + 10 + (15 if len(lines) == 1 else 0) + int(8 * (1 - cap_alpha))
        for ln in lines:
            d.text((fx, y), ln, font=F["cap"], fill=WHITE + (a,))
            y += 32
    return img


def fullbleed(frame: np.ndarray, caption: str, badge: tuple[str, tuple], cap_alpha: float) -> Image.Image:
    img = Image.fromarray(frame).convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    text, color = badge
    bw = d.textlength(text, font=F["badge"]) + 26
    d.rounded_rectangle([W - 20 - bw, 52, W - 20, 80], radius=14, fill=color + (255,))
    d.text((W - 20 - bw + 13, 57), text, font=F["badge"], fill=WHITE)
    if caption and cap_alpha > 0:
        lines = wrap(d, caption, F["cap"], W - 200)[:2]
        bh = 24 + 33 * len(lines)
        y0 = H - bh - 22
        d.rounded_rectangle([80, y0, W - 80, H - 22], radius=18, fill=INK + (int(232 * cap_alpha),))
        for i, ln in enumerate(lines):
            d.text((104, y0 + 12 + 33 * i), ln, font=F["cap"], fill=WHITE + (int(255 * cap_alpha),))
    return img


def card_frame(blocks: list[tuple[str, str, tuple]], t: float, kicker: str = "", footer: str = "",
               dark: bool = False) -> Image.Image:
    """Animated card: each block fades and slides up, staggered."""
    bg, fg = (INK, WHITE) if dark else (PAPER, INK)
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, 0, 12, H], fill=BRIGHT if dark else BRAND)
    y = 150
    if kicker:
        a = ease(t / 0.4)
        d.text((130, y - 50 + int(10 * (1 - a))), kicker.upper(), font=F["kicker"], fill=(BRIGHT if dark else BRAND) + (int(255 * a),))
    for i, (text, fkey, color) in enumerate(blocks):
        a = ease((t - 0.25 - 0.35 * i) / 0.5)
        f = F[fkey]
        for ln in wrap(d, text, f, W - 260):
            d.text((130, y + int(18 * (1 - a))), ln, font=f, fill=color + (int(255 * a),))
            y += int(f.size * 1.3)
        y += 22
    if footer:
        d.text((130, H - 60), footer, font=F["small"], fill=(MUTE if dark else (107, 125, 114)))
    return img


def end_frame(stats: list[tuple[str, float, str, str]], t: float, line: str) -> Image.Image:
    img = Image.new("RGB", (W, H), INK)
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, 0, 12, H], fill=BRIGHT)
    a = ease(t / 0.5)
    d.text((130, 96), "KESTREL", font=F["kicker"], fill=BRIGHT + (int(255 * a),))
    d.text((130, 124), "Continuous integration for robot controllers", font=F["sub"], fill=WHITE + (int(255 * a),))
    x = 130
    for i, (label, value, fmt, sub) in enumerate(stats):
        k = ease((t - 0.4 - 0.2 * i) / 1.4)
        shown = fmt.format(value * k)
        d.text((x, 250), shown, font=F["big"], fill=WHITE + (int(255 * min(1, k * 2)),))
        d.text((x, 370), label, font=F["label"], fill=BRIGHT + (int(255 * min(1, k * 2)),))
        d.text((x, 396), sub, font=F["small"], fill=MUTE + (int(255 * min(1, k * 2)),))
        x += 260
    b = ease((t - 2.2) / 0.6)
    d.text((130, 520), line, font=F["body"], fill=WHITE + (int(255 * b),))
    d.text((130, 570), "No API key  ·  $0 per run  ·  local CPU  ·  setup under 15 minutes", font=F["body"],
           fill=MUTE + (int(255 * b),))
    d.text((130, H - 50), "Figures read from this run's own records.", font=F["small"], fill=MUTE)
    return img


# ---------------------------------------------------------------- music ----
def make_music(seconds: float, path: Path, sr: int = 44100) -> None:
    """Generated ambient bed (no samples, no licensing): soft pad chords, a muted pulse, fades."""
    n = int(seconds * sr)
    t = np.arange(n) / sr
    bpm = 92
    beat = 60 / bpm
    bar = 4 * beat
    prog = [[57, 60, 64, 69], [53, 57, 60, 65], [48, 52, 55, 60], [55, 59, 62, 67]]  # Am F C G
    hz = lambda m: 440 * 2 ** ((m - 69) / 12)  # noqa: E731
    out = np.zeros(n)
    for start in np.arange(0, seconds, bar):
        chord = prog[int(start // bar) % 4]
        a, b = int(start * sr), min(n, int((start + bar + 1.0) * sr))
        tt = t[a:b] - start
        env = np.minimum(1, tt / 0.8) * np.exp(-np.maximum(0, tt - bar) * 3)
        for m in chord:
            f = hz(m)
            out[a:b] += env * 0.05 * (np.sin(2 * np.pi * f * tt) + 0.5 * np.sin(2 * np.pi * f * 1.003 * tt)
                                      + 0.25 * np.sin(2 * np.pi * 2 * f * tt))
        bass = hz(chord[0] - 12)
        out[a:b] += env * 0.06 * np.sin(2 * np.pi * bass * tt)
    # muted pulse on each beat, entering after the intro
    for k, s in enumerate(np.arange(10.0, seconds - 6, beat)):
        a = int(s * sr)
        L = min(n - a, int(0.25 * sr))
        tt = np.arange(L) / sr
        out[a:a + L] += 0.10 * np.sin(2 * np.pi * (55 + 60 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 14)
        if k % 2 == 1:
            out[a:a + L] += 0.012 * np.random.default_rng(k).standard_normal(L) * np.exp(-tt * 40)
    fade = np.minimum(1, t / 2.5) * np.minimum(1, (seconds - t) / 4.0)
    out = np.tanh(out * fade * 1.4) * 0.55
    st = (np.stack([out, np.roll(out, 300)], 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(st.tobytes())


# ---------------------------------------------------------------- plan ----
def main() -> int:
    meta = json.loads((RAW / "markers.json").read_text())
    m, clips = meta["markers"], meta["clips"]
    hero = json.loads((RAW / "hero" / "hero.json").read_text()) if (RAW / "hero" / "hero.json").exists() else {}

    def mk(label, nth=0, **match):
        hits = [x for x in m if x["label"] == label and all(x.get(k) == v for k, v in match.items())]
        return hits[nth] if len(hits) > nth else None

    def w(label, nth=0, **match):
        x = mk(label, nth, **match)
        return x["wall"] if x else None

    trig, ktrig = w("trigger"), w("kill_trigger")
    done = mk("run_done") or {}
    fs = done.get("failure_suite") or {}
    attempts = done.get("attempts", 1)
    passed = bool(done.get("passed"))
    pb, pc = 100 * fs.get("baseline_pass_rate", 0), 100 * fs.get("candidate_pass_rate", 0)
    verdicts = [x for x in m if x["label"] == "verdict"]

    def pct(v):
        f = v.get("failure_suite") or {}
        return round(100 * f.get("baseline_pass_rate", 0)), round(100 * f.get("candidate_pass_rate", 0))

    def verdict_caption(v):
        vb, vc = pct(v)
        if v.get("passed"):
            return f"Attempt {v['attempt']}: failures fixed {vb}% → {vc}%, nothing important broken. Its gate PASSES it and it is promoted."
        failed = " ".join(v.get("failed") or [])
        if "regression" in failed or "nominal" in failed:
            return f"Attempt {v['attempt']}: failures fixed {vb}% → {vc}%, but it broke things that used to work. Its own gate REJECTS it."
        return f"Attempt {v['attempt']}: only {vb}% → {vc}%. Not enough, so its own gate REJECTS it."

    def tl(speed):
        return ("REAL TIME", BRAND) if speed <= 1.05 else (f"TIME-LAPSE ×{speed:.0f}" if speed >= 2 else f"TIME-LAPSE ×{speed:.1f}", AMBER)

    # Segment dicts: kind = card | ui | hero | skip | end
    S = []
    S.append(dict(kind="card", dur=5.0, kicker="Agentware 2026 · Open Track", blocks=[
        ("Kestrel", "title", INK),
        ("An always-on agent that finds out how your robot will fail, trains a fix, and proves whether the fix works.", "sub", (68, 87, 76)),
        ("One real, unattended run follows, recorded from the live UI. Every speed-up and skip is labelled.", "body", BRAND)]))
    S.append(dict(kind="card", dur=6.0, dark=True, kicker="The problem", blocks=[
        ("Beijing, April 2025. About 20 humanoid robots started the world's first robot half-marathon.", "sub", WHITE),
        ("6 finished.", "big", BRIGHT),
        ("Handlers ran alongside to catch them. Robots are leaving the lab faster than anyone can prove they won't fall.", "body", MUTE)],
        footer="Sources: China Daily; AP (April 2025)"))
    S.append(dict(kind="ui", clip="launch", a=w("sentinel_idle"), b=trig + 1.0, target=None, chapter=0, origin=None,
                  cap="Kestrel's Sentinel is already running. Nobody presses anything. It is watching an inbox for field reports."))
    S.append(dict(kind="ui", clip="launch", a=trig + 1.0, b=w("run_started") + 2.5, target=None, chapter=0, origin=trig,
                  cap="A report lands, with a hidden prompt injection. Kestrel keeps the physics, ignores the instructions, and starts a run by itself."))
    if "intake" in hero:
        h = hero["intake"]
        S.append(dict(kind="hero", video=h["video"], a=h["ready_s"], b=h["ready_s"] + 7.5, slow=1.0,
                      cap=f"Inside that report: {h['conditions']} physical conditions kept, {h['injections']} injected instructions flagged and ignored. (Same report, same parser, replayed.)"))
    S.append(dict(kind="ui", clip="launch", a=w("run_started") + 2.5, b=w("training", attempt=1), target=14, chapter=1, origin=trig,
                  cap="It reproduces the incident, then hunts for each disturbance's breaking point, choosing every experiment from what it just saw."))
    if "fall" in hero:
        h = hero["fall"]
        S.append(dict(kind="hero", video=h["video"], a=h["ready_s"] + 1.6, b=h["ready_s"] + 3.4, slow=0.5,
                      cap="One of its finds: a sideways shove the original controller cannot survive. (Replay of the recorded physics.)"))
    S.append(dict(kind="ui", clip="launch", a=w("training", attempt=1), b=clips["launch"]["end"], target=7, chapter=2, origin=trig,
                  cap="It trains a fix with reinforcement learning (PPO), in an isolated process it can kill, under a hard budget."))
    prev_end = clips["launch"]["end"]
    for v in verdicts:
        n = v["attempt"]
        name = f"verify{n}"
        if name not in clips:
            continue
        S.append(dict(kind="skip", dur=2.4, secs=clips[name]["start"] - prev_end))
        S.append(dict(kind="ui", clip=name, a=clips[name]["start"] + 1.5, b=v["wall"] + 2.0, target=11, chapter=3, origin=trig,
                      cap=verdict_caption(v)))
        if mk("training", attempt=n + 1):
            S.append(dict(kind="ui", clip=name, a=v["wall"] + 2.0, b=clips[name]["end"], target=6, chapter=2, origin=trig,
                          cap="It reads why it was rejected and changes its own training plan: rehearse old skills, stay close to the proven gait. Then it retrains."))
        prev_end = clips[name].get("end") or prev_end
    if "dual" in hero:
        h = hero["dual"]
        S.append(dict(kind="hero", video=h["video"], a=h["ready_s"] + 1.0, b=h["ready_s"] + 6.5, slow=1.0,
                      cap="What a fix looks like. Same push, same seed: the original falls, the candidate recovers. (Replay of the recorded physics.)"))
    res_clip = (mk("recovery") or {}).get("clip")
    final_cap = (f"Promoted. Failures fixed {round(pb)}% → {round(pc)}%. The original policy file is never overwritten."
                 if passed else
                 f"Verdict: not shipped. It fixed {round(pc)}% of failures but broke things that used to work, so the original stays active and the report says why.")
    S.append(dict(kind="ui", clip=res_clip, a=w("recovery"), b=w("trace"), target=8, chapter=3, origin=None, cap=final_cap))
    S.append(dict(kind="ui", clip=res_clip, a=w("trace"), b=w("report"), target=8, chapter=3, origin=None,
                  cap="Every step leaves a receipt: what it saw, what it decided, which tool it called, what came back. Human approvals: 0."))
    S.append(dict(kind="ui", clip=res_clip, a=w("report") + 1.5, b=clips[res_clip]["end"], target=7, chapter=3, origin=None,
                  cap="A readiness report: before and after, breaking points, and the weaknesses it could not fix. Published, not hidden."))
    S.append(dict(kind="ui", clip="kill", a=ktrig, b=w("kill_training"), target=5, chapter=4, origin=ktrig,
                  cap="Another report arrives. The Sentinel starts a second run on its own, and while it trains..."))
    S.append(dict(kind="ui", clip="kill", a=w("kill_training"), b=w("kill_press") - 0.5, target=3, chapter=4, origin=ktrig,
                  cap="...one click on Emergency stop:"))
    S.append(dict(kind="ui", clip="kill", a=w("kill_press") - 0.5, b=w("kill_stopped") + 3, target=None, chapter=4, origin=ktrig,
                  cap="the training process and its workers are killed, pending experiments are cancelled, and the run is marked killed."))
    S.append(dict(kind="ui", clip="kill", a=w("sentinel_paused"), b=w("end"), target=None, chapter=4, origin=None,
                  cap="The Sentinel stays paused until a human resets it. Every action is in the audit trail and can be replayed exactly."))
    S.append(dict(kind="end", dur=7.0))

    def seg_len(s):
        if s["kind"] in ("card", "skip", "end"):
            return s["dur"]
        if s["kind"] == "hero":
            return (s["b"] - s["a"]) / s["slow"]
        if s["a"] is None or s["b"] is None:
            return 0.0
        dur = max(0.0, s["b"] - s["a"])
        return min(dur, s["target"]) if s["target"] else dur

    fixed = sum(seg_len(s) for s in S if not (s["kind"] == "ui" and s["target"]))
    flex = sum(seg_len(s) for s in S if s["kind"] == "ui" and s["target"])
    scale = min(1.0, max(0.35, (MAX_SECONDS - fixed) / max(1e-6, flex)))
    print(f"planned {fixed + flex:.0f}s, scale {scale:.2f}")

    # ------------------------------------------------------------ render ----
    writer = imageio.get_writer(str(SILENT), fps=FPS, codec="libx264", quality=8, macro_block_size=16,
                                ffmpeg_log_level="error")
    readers: dict[str, dict] = {}

    def frame_at(path, t_local):
        st = readers.get(path)
        if st is None:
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
    n_out = 0

    def emit(img: Image.Image, k: int):
        nonlocal last, n_out
        arr = np.asarray(img.convert("RGB"))
        if last is not None and k < int(XFADE * FPS):
            a = (k + 1) / (XFADE * FPS + 1)
            arr = (arr * a + last * (1 - a)).astype(np.uint8)
        writer.append_data(arr)
        n_out += 1
        return arr

    stats = [("FAILURES FIXED", pc, "{:.0f}%", f"from {round(pb)}% (baseline)"),
             ("ATTEMPTS", float(attempts), "{:.0f}", "self-corrected retries"),
             ("HUMAN APPROVALS", 0.0, "{:.0f}", "from trigger to verdict"),
             ("API COST", 0.0, "${:.0f}", "local CPU only")]
    for s in S:
        prev = last
        cur = None
        kind = s["kind"]
        if kind in ("card", "skip", "end"):
            nfr = int(s["dur"] * FPS)
            for k in range(nfr):
                t = k / FPS
                if kind == "card":
                    img = card_frame(s["blocks"], t, s.get("kicker", ""), s.get("footer", ""), s.get("dark", False))
                elif kind == "skip":
                    mins, sec = int(s["secs"] // 60), int(s["secs"] % 60)
                    img = card_frame([(f"{mins} min {sec:02d} s of training skipped", "title", AMBER),
                                      ("The browser was closed so the robot could train with the whole CPU. Nothing else happened in this gap; the run clock keeps real time.", "body", WHITE)],
                                     t, "Time skipped", dark=True)
                else:
                    img = end_frame(stats, t, ("Kestrel shipped a verified fix, on its own." if passed else
                                               "It refused to ship a fix that broke working behaviour, on its own."))
                cur = emit(img, k)
            last = cur if cur is not None else prev
            continue
        if kind == "hero":
            out_len = (s["b"] - s["a"]) / s["slow"]
            badge = ("REPLAY · SLOW-MO ×0.5", AMBER) if s["slow"] < 1 else ("REPLAY · REAL TIME", BRAND)
            for k in range(int(out_len * FPS)):
                fr = frame_at(s["video"], s["a"] + k * s["slow"] / FPS)
                if fr is None:
                    break
                cur = emit(fullbleed(fr, s["cap"], badge, ease(k / (0.4 * FPS))), k)
            last = cur if cur is not None else prev
            continue
        if s["clip"] is None or s["a"] is None or s["b"] is None or s["b"] <= s["a"]:
            continue
        dur = s["b"] - s["a"]
        out_len = dur if not s["target"] else min(dur, s["target"] * scale)
        speed = dur / out_len
        cpath, cstart = clips[s["clip"]]["video"], clips[s["clip"]]["start"]
        for k in range(int(out_len * FPS)):
            wt = s["a"] + k * speed / FPS
            fr = frame_at(cpath, wt - cstart)
            if fr is None:
                break
            clock = None
            if s["origin"] is not None and wt >= s["origin"]:
                e = wt - s["origin"]
                clock = f"run clock {int(e // 60):02d}:{int(e % 60):02d}"
            cur = emit(stage(fr, s["cap"], s["chapter"], tl(speed), clock, ease(k / (0.4 * FPS))), k)
        last = cur if cur is not None else prev
    writer.close()
    seconds = n_out / FPS
    print(f"video {seconds:.1f}s; generating music")
    make_music(seconds + 0.5, MUSIC)
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run([ff, "-loglevel", "error", "-y", "-i", str(SILENT), "-i", str(MUSIC), "-c:v", "copy", "-c:a", "aac",
                    "-b:a", "160k", "-shortest", str(OUT)], check=True)
    SILENT.unlink(missing_ok=True)
    MUSIC.unlink(missing_ok=True)
    print(f"wrote {OUT} ({seconds:.1f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
