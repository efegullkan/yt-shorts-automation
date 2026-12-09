"""
Video render engine (browser based).

Usage:
    from engine.render import generate_video
    result = generate_video(scenes, "output.mp4", theme={"brand": "SCALE OF THE UNIVERSE", "accent": "#ffd24a"})

Flow: headless Chromium instances draw the scene frame by frame (in parallel) -> FFmpeg encodes 1 s
chunks -> chunks are concatenated -> synthesised music/effects are mixed in.
Every call uses its own temp folder, so several videos can be rendered safely at the same time.
"""
import asyncio
import base64
import json
import re
import os
import shutil
import subprocess
import tempfile
import time

from . import textures, templates, audio

SCENE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scene")
W, H, FPS = 1080, 1920, 60
CHUNK = FPS

DEFAULT_THEME = {"brand": "COSMIC SCALE", "accent": "#ffd24a", "source": "Source: NASA", "bg": "space", "lang": "en"}


class RenderError(RuntimeError):
    """A possibly transient render error (may be retried)."""


class RenderCancel(Exception):
    """Render was stopped at the user's request."""


class PlanError(RenderError):
    """Invalid plan: retrying won't help, the plan must be fixed."""


def compute_hits(scenes, interval=1.9):
    """Adds a camera-beat time roughly every 2 s to each scene (sc["beats"], seconds within the scene).
    If word timings exist the beat is snapped to the start of a word, so the picture "hits" with the speech."""
    for sc in scenes:
        if sc.get("type") in templates.OLD_KINDS:
            sc["beats"] = []
            continue
        dur = float(sc.get("dur") or 0)
        candidates = [float(w["s"]) for w in sc.get("words") or []] or [interval * k for k in range(1, 20)]
        beats, last = [], 0.0
        for t in candidates:
            if t - last >= interval and t < dur - 0.6:
                beats.append(round(t, 3))
                last = t
        sc["beats"] = beats
    return scenes


UNACCENTED = {"hook_title", "question_cta", "big_number", "percent_ring", "word_card", "photo_split"}   # the number/word is already huge on screen


CONJUNCTION = {"ile", "ve", "de", "da", "bile", "ama", "gibi", "için", "daha", "çok", "kadar", "olan", "bir", "ya", "veya",
          "and", "or", "the", "to", "und", "oder", "mit", "der", "die", "das"}


def _clean(w):
    return re.sub(r"[^\w%]", "", (w or "").casefold())


def compute_accents(scenes, at_most=2, interval=1.4):
    """Adds sc["pops"] = [{"t", "text"}] so numbers and [[foreign]] words in the narration pop up as stickers
    at the moment they are spoken. Scenes without word timings (no audio) get no stickers."""
    for sc in scenes:
        sc["pops"] = []
        word_list = sc.get("words") or []
        if sc.get("type") in UNACCENTED or sc.get("type") in templates.OLD_KINDS or not word_list:
            continue
        dur = float(sc.get("dur") or 0)
        candidate = []
        for phrase in re.findall(r"\[\[(.+?)\]\]", sc.get("say") or ""):
            first = _clean(phrase.split()[0]) if phrase.split() else ""
            for w in word_list:
                if _clean(w["w"]) == first:
                    candidate.append((float(w["s"]), phrase.strip(), 0))
                    break
        for i, w in enumerate(word_list):
            if not re.search(r"\d", w["w"]):
                continue
            number = re.sub(r"[^\w%,.]+$", "", w["w"]).strip(",.")
            previous = _clean(word_list[i - 1]["w"]) if i else ""
            next = word_list[i + 1]["w"] if i + 1 < len(word_list) else ""
            if previous == "yüzde":
                text, t = "%" + number, float(word_list[i - 1]["s"])
            elif next and re.fullmatch(r"[^\W\d_]{1,12}[.,!?]?", next) and _clean(next) not in CONJUNCTION:
                text, t = f"{number} {next.rstrip('.,!?')}", float(w["s"])
            else:
                text, t = number, float(w["s"])
            candidate.append((t, text, 1))
        selected, last = [], -9.0
        for t, text, _ in sorted(candidate, key=lambda x: (x[2], x[0])):
            if len(selected) >= at_most or t > dur - 0.6:
                continue
            if all(abs(t - s_["t"]) >= interval for s_ in selected):
                selected.append({"t": round(t, 3), "text": text[:28]})
        sc["pops"] = sorted(selected, key=lambda x: x["t"])
    return scenes


def validate_plan(scenes):
    """Checks the plan against the catalog before rendering; stops with a descriptive message if it is invalid."""
    errors = templates.validate_plan(scenes, new_templates=False)
    if errors:
        raise PlanError("; ".join(errors[:8]) + (f" (+{len(errors) - 8} more errors)" if len(errors) > 8 else ""))


def _page_url():
    return "file:///" + os.path.join(SCENE, "index.html").replace("\\", "/").lstrip("/")


async def _open_page(pw, init_js):
    browser = await pw.chromium.launch(args=["--disable-lcd-text", "--force-color-profile=srgb",
                                             "--hide-scrollbars", "--mute-audio"])
    page = await browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    await page.add_init_script(init_js)
    await page.goto(_page_url())
    try:
        await page.wait_for_function("window.__ready === true || window.__error", timeout=60000)
    except Exception:
        await browser.close()
        raise RenderError("Scene failed to load: " + "; ".join(errors))
    err = await page.evaluate("window.__error || null")
    if err or errors:
        await browser.close()
        raise RenderError("Scene error: " + (err or "; ".join(errors)))
    return browser, page


async def _worker(pw, init_js, queue, temp, done, report, dur, audit=None, findings=None):
    browser, page = await _open_page(pw, init_js)
    cdp = await page.context.new_cdp_session(page)
    try:
        while not dur["yes"]:
            try:
                n, f0, f1 = queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            final = os.path.join(temp, f"part_{n:04d}.mp4")
            tmp = os.path.join(temp, f"part_{n:04d}.part.mp4")
            proc = await asyncio.create_subprocess_exec(
                "ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "mjpeg",
                "-framerate", str(FPS), "-i", "-",
                "-vf", "scale=in_range=full:out_range=tv,format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-threads", "2",
                "-g", str(FPS * 2), "-r", str(FPS), "-color_primaries", "bt709", "-color_trc", "bt709",
                "-colorspace", "bt709", tmp, stdin=asyncio.subprocess.PIPE)
            try:
                for f in range(f0, f1):
                    await page.evaluate("t => window.renderFrame(t)", f / FPS)
                    if audit and f in audit:           # layout audit: overflowing / too-small text (free)
                        try:
                            for b in await page.evaluate("window.audit ? window.audit() : []") or []:
                                findings.append(dict(b, scene=audit[f]))
                        except Exception:
                            pass
                    shot = await cdp.send("Page.captureScreenshot",
                                          {"format": "jpeg", "quality": 92, "optimizeForSpeed": True})
                    proc.stdin.write(base64.b64decode(shot["data"]))
                    await proc.stdin.drain()
            finally:
                proc.stdin.close()
            if await proc.wait() != 0:
                raise RenderError(f"FFmpeg failed for chunk {n}")
            os.replace(tmp, final)
            done.append(n)
            report(len(done))
    finally:
        await browser.close()


async def _render_all(scenes, theme, temp, worker, progress, stop=None):
    from playwright.async_api import async_playwright
    init_js = ("window.PLAN = " + json.dumps({"fps": FPS, "scenes": scenes}, ensure_ascii=False) + ";"
               "window.THEME = " + json.dumps(theme, ensure_ascii=False) + ";")
    total_frames = int(round(sum(s["dur"] for s in scenes) * FPS))
    jobs = [(n, f0, min(total_frames, f0 + CHUNK)) for n, f0 in enumerate(range(0, total_frames, CHUNK))]
    queue = asyncio.Queue()
    for j in jobs:
        queue.put_nowait(j)
    done = []
    # inspect the frame at 72% of each scene (animations have settled by then)
    audit, head = {}, 0.0
    for i, s in enumerate(scenes, 1):
        audit[int(round((head + float(s["dur"]) * 0.72) * FPS))] = i
        head += float(s["dur"])
    findings = []
    dur = {"yes": False}

    def report(k):
        if progress:
            progress(k, len(jobs))
        if stop and stop():             # check for a cancel request after each chunk
            dur["yes"] = True

    async with async_playwright() as pw:
        await asyncio.gather(*[_worker(pw, init_js, queue, temp, done, report, dur, audit, findings)
                               for _ in range(min(worker, len(jobs)))])
    if dur["yes"]:
        raise RenderCancel("Render cancelled")
    unique = []
    for b in sorted(findings, key=lambda x: x.get("scene", 0)):
        if b not in unique:
            unique.append(b)
    return [os.path.join(temp, f"part_{n:04d}.mp4") for n, _, _ in jobs], total_frames, unique


def default_worker():
    return max(1, min(10, (os.cpu_count() or 2) // 2))


def generate_video(scenes, output, theme=None, worker=None, progress=None, temp_root=None, stop=None, music=None):
    """Renders the plan to MP4. Returns: {"duration_sec", "render_sec", "frame", "size_mb"}."""
    if not shutil.which("ffmpeg"):
        raise RenderError("FFmpeg not found.")
    validate_plan(scenes)
    theme = {**DEFAULT_THEME, **(theme or {})}
    compute_hits(scenes)
    compute_accents(scenes)
    worker = worker or default_worker()
    textures.prepare_textures()
    os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
    t0 = time.perf_counter()
    temp = tempfile.mkdtemp(prefix="render_", dir=temp_root)
    try:
        files, nframes, audit = asyncio.run(_render_all(scenes, theme, temp, worker, progress, stop))
        lst = os.path.join(temp, "list.txt")
        with open(lst, "w", encoding="utf-8") as fh:
            fh.writelines("file '{}'\n".format(f.replace("\\", "/")) for f in files)
        silent = os.path.join(temp, "silent.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
                        "-c", "copy", silent], check=True)
        audio.PLAN[:] = scenes
        audio.MUSIC = music                      # royalty-free track (synthesised music if none)
        wav = os.path.join(temp, "audio.wav")
        audio.build_audio(wav)
        tmp = os.path.join(temp, "last.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", silent, "-i", wav, "-map", "0:v", "-map", "1:a",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
                        "-ar", "44100", "-shortest", "-movflags", "+faststart", tmp], check=True)
        shutil.move(tmp, output)
        try:                                 # cover frame for the dashboard (1st second of the video)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1.0", "-i", output, "-frames:v", "1",
                            "-vf", "scale=360:-2", "-q:v", "4", os.path.splitext(output)[0] + ".jpg"], check=True, timeout=60)
        except (subprocess.SubprocessError, OSError):
            pass
    except subprocess.CalledProcessError as e:
        raise RenderError(f"FFmpeg concat error: {e}") from e
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    return {"duration_sec": round(sum(s["dur"] for s in scenes), 2),
            "render_sec": round(time.perf_counter() - t0, 1),
            "frame": nframes, "audit": audit[:30],
            "size_mb": round(os.path.getsize(output) / 1024 ** 2, 1)}


def preview(scenes, times, folder, theme=None):
    """Saves the frames at the given seconds as PNG (quick visual check)."""
    validate_plan(scenes)
    theme = {**DEFAULT_THEME, **(theme or {})}
    compute_hits(scenes)
    compute_accents(scenes)
    textures.prepare_textures()
    os.makedirs(folder, exist_ok=True)

    async def run():
        from playwright.async_api import async_playwright
        init_js = ("window.PLAN = " + json.dumps({"fps": FPS, "scenes": scenes}, ensure_ascii=False) + ";"
                   "window.THEME = " + json.dumps(theme, ensure_ascii=False) + ";")
        out = []
        async with async_playwright() as pw:
            browser, page = await _open_page(pw, init_js)
            for t in times:
                await page.evaluate("t => window.renderFrame(t)", t)
                p = os.path.join(folder, f"preview_{t:06.2f}.png")
                await page.screenshot(path=p)
                out.append(p)
            await browser.close()
        return out

    return asyncio.run(run())
