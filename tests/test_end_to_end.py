"""
End-to-end test: channel → queue → worker (AI pipeline → voiceover → render) → approval → rejection → regeneration.
Claude and ElevenLabs are simulated; the render is real.
Run: python -m tests.test_end_to_end
"""
import os
import subprocess
import sys
import tempfile

ROOT = tempfile.mkdtemp()
os.environ.update({"DATABASE_KIND": "sqlite", "SQLITE_PATH": os.path.join(ROOT, "t.db"), "DATA_FOLDER": os.path.join(ROOT, "data"),
                   "ANTHROPIC_API_KEY": "test", "ELEVENLABS_API_KEY": "test", "RENDER_WORKER": "2"})

import engine.render as mr  # noqa: E402
from tests import test_voice, test_ai  # noqa: E402
from app import db, repo, worker, voiceover  # noqa: E402
from app.ai import claude  # noqa: E402

ERRORS = []


def check(condition, description):
    print(("  ✓ " if condition else "  ✗ ") + description)
    if not condition:
        ERRORS.append(description)


def different_final(sen):
    """The ending of a regenerated video must not repeat the channel's previous ending (new rule)."""
    sen["scenes"][-1]["narration"] = "Güneş bir gün sönerse Dünya'da neler olur, hiç düşündün mü?"
    return sen


def main():
    db.apply_migrations(log=lambda m: None)
    ai_session = test_ai.FakeSession([
        lambda g: test_ai.message_response(test_ai.create_script(), g["model"], 3000, 2500, write=6500),
        lambda g: test_ai.message_response(test_ai.editor_response(9, prev=6), g["model"], 3500, 2600, reading=6500),
        lambda g: test_ai.message_response(different_final(test_ai.create_script()), g["model"], 9500, 2500, reading=6000),
        lambda g: test_ai.message_response(test_ai.editor_response(8, scenes=different_final(test_ai.create_script())["scenes"]), g["model"], 6000, 500),
    ])
    # if the quality check gives a low score for visual reasons: only the visual plan is rebuilt. The model narration
    # even if it tries to change it (scene 2) the narration must be kept; a real image query is added to scene 3.
    def visual_response(g):
        sah = test_ai.create_script()["scenes"]
        f2 = dict(sah[1], scene=2, action="replace", shot="sun close-up", narration="CHANGED NARRATION", broll=["Sun"])
        return test_ai.message_response({"fixes": [f2]}, g["model"], 4000, 600)
    ai_session.visual = visual_response
    el_session = test_voice.FakeEl()
    # bind the fakes at class level (both APIs use the same requests module)
    c_init, e_init = claude.Claude.__init__, voiceover.ElevenLabs.__init__
    claude.Claude.__init__ = lambda self, *a, **k: c_init(self, *a, **{**k, "session": ai_session, "sleep": lambda s: None})
    voiceover.ElevenLabs.__init__ = lambda self, *a, **k: e_init(self, *a, **{**k, "session": el_session, "sleep": lambda s: None})

    print("Channel and queue:")
    kid = repo.save_channel({"name": "Cosmic Scale", "lang": "tr", "content_kind": "script", "niche": "Space scales",
                             "style_guide": "Short, curiosity-sparking", "accent_color": "#ffd24a", "publish_hours": "19:00",
                             "daily_video": "1", "status": "active", "voice_id": "testAudio12345", "voice_speed": "1.05",
                             "target_duration": "40", "backdrop": "space", "web_search": "0", "source_note": "Source: NASA"})
    [vid] = repo.generate_for_channel(kid)
    check(repo.video(vid)["status"] == "queued", "video queued (no plan)")

    print("\nWorker: script → audio → render (real render, takes a few minutes):")
    worker.process_one_job()
    v = repo.video(vid)
    check(v["status"] == "approval_pending", f"video approval pending (status: {v['status']}, error: {(v['error'] or '')[:200]})")
    check(v["topic"].startswith("Güneş") and v["title"] == "Güneş'in İçine Kaç Dünya Sığar?", f"topic/title: {v['topic']}")
    check(v["ai_notes"]["editor"]["average"] == 9.0 and len(v["ai_notes"]["facts"]) == 5, "editor score and facts recorded")
    kal = v["ai_notes"].get("quality") or {}
    if not kal.get("passed", True) or kal.get("visual_again") or kal.get("visual_again_tried") is not None:
        requests_g = [i for i in ai_session.requests if "VISUAL RE-PLAN" in i["body"]["messages"][0]["content"]]
        check(len(requests_g) == 1 and (kal.get("visual_again") or kal.get("visual_again_tried") is not None),
                f"on a low score for visual reasons only the visual plan was rebuilt and the video re-rendered "
                f"({kal.get('previous_score', kal.get('score'))} → {kal.get('score') if kal.get('visual_again') else kal.get('visual_again_tried')})")
        check(all("CHANGED" not in s["say"] for s in v["plan"]["scenes"]),
                "in the rebuilt visual plan the narration (and thus the audio) was kept exactly")

    check(kal.get("score") is not None and set(kal.get("criteria", {})) >= {"variety", "slide_not", "opening"}
            and kal.get("measurement", {}).get("average") is not None,
            f"automatic quality check ran after render and measured the video ({kal.get('score')}/10)")
    scenes = v["plan"]["scenes"]
    check(all(s.get("voice") and s.get("words") for s in scenes), "all scenes voiced, word timings present")
    check(all(not os.path.isabs(s["voice"]["file"]) for s in scenes), "audio files stored portably (file name only)")
    calls = repo.video_api_calls(vid)
    steps = [c["step"] for c in calls]
    check(steps[:5] == ["topic", "research", "narrative", "script", "editor"] and steps[5:] in (["audio_all"], ["audio_all", "visual_plan"]),
            f"API calls recorded, narration read in one pass: {steps}")
    check(v["cost_usd"] > 0 and abs(v["cost_usd"] - sum(c["cost_usd"] for c in calls)) < 1e-9,
            f"video cost: {v['cost_usd']:.4f} $")
    ai_cost = sum(c["cost_usd"] for c in calls if not c["step"].startswith("audio"))
    check(ai_cost < 0.01 and v["ai_notes"]["editor"]["fixed"],
            f"AI cost per video including the editor fix is under $0.01: {ai_cost:.4f} $")
    path = os.path.join(worker.SETTING.video_folder, v["file"])
    check(os.path.exists(path) and abs(v["duration_sec"] - sum(s["dur"] for s in scenes)) < 0.05, f"video file: {v['duration_sec']} s")
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate",
                        "-of", "compact", path], capture_output=True, text=True)
    check("1080" in r.stdout and "60/1" in r.stdout and "audio" in r.stdout, "1080x1920, 60 fps, with audio")
    events = [o["description"] for o in repo.video_events(vid) if o["event"] == "stage"]
    check(events[:4] == [repo.STAGES[a] for a in ("script", "audio", "visual", "render")]
            and events[4:] in ([], [repo.STAGES["visual"], repo.STAGES["render"]]), f"stages in order: {events}")
    print("    video:", path)

    print("\nReject → regeneration (visual reason):")
    fresh = repo.reject(vid, "visual", "chart is messy", True)
    request_prev = len(ai_session.requests)
    el_prev = len(el_session.requests)
    real_render = mr.generate_video
    mr.generate_video = lambda scenes, output, **kw: (open(output, "wb").close() or
                                                   {"duration_sec": round(sum(s["dur"] for s in scenes), 2),
                                                    "render_sec": 0.1, "frame": 1, "size_mb": 0.0})
    try:
        worker.process_one_job()
    finally:
        mr.generate_video = real_render
    yv = repo.video(fresh)
    new_steps = [c["step"] for c in repo.video_api_calls(fresh)]
    check(yv["status"] == "approval_pending", "new video awaiting approval")
    check(len([i for i in ai_session.requests[request_prev:] if "VISUAL RE-PLAN" not in i["body"]["messages"][0]["content"]]) == 2
            and new_steps[:2] == ["script", "editor"],
            f"topic and research were not repeated: {new_steps}")
    check("chart is messy" in ai_session.requests[request_prev]["body"]["messages"][0]["content"],
            "the reject note was passed to the scriptwriter")
    # because the ending sentence changes (the channel's previous ending can't be repeated) the narration is read again once
    check(len(el_session.requests) - el_prev <= 1 and sum(a.startswith("audio_") for a in new_steps) <= 1,
            "the voiceover ran at most once during regeneration (for the changed narration)")

    print("\nWithout a key (fallback behaviour):")
    worker.SETTING = type(worker.SETTING)(anthropic_key="", elevenlabs_key="")
    [v3] = repo.generate_for_channel(kid)
    mr.generate_video = lambda scenes, output, **kw: (open(output, "wb").close() or
                                                   {"duration_sec": 1.0, "render_sec": 0.1, "frame": 1, "size_mb": 0.0})
    try:
        worker.process_one_job()
    finally:
        mr.generate_video = real_render
    v3d = repo.video(v3)
    check(v3d["status"] == "approval_pending" and v3d["ai_notes"].get("pipeline") == "sample_plan",
            "without an API key the video was produced from a sample plan (the system keeps working)")


if __name__ == "__main__":
    main()
    print(f"\n{'ALL TESTS PASSED' if not ERRORS else str(len(ERRORS)) + ' TESTS FAILED'} [end-to-end]")
    sys.exit(1 if ERRORS else 0)
