"""
Repository layer tests. Runs in two modes:
  python -m tests.test_repo sqlite     -> local SQLite
  python -m tests.test_repo psql       -> real PostgreSQL (through the psql command; no driver needed)
  python -m tests.test_repo postgres   -> real PostgreSQL (with psycopg; using the .env settings)
"""
import json
import os
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

MOD = sys.argv[1] if len(sys.argv) > 1 else "sqlite"
if MOD == "sqlite":
    os.environ["DATABASE_KIND"] = "sqlite"
    os.environ["SQLITE_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
elif MOD == "psql":
    os.environ["DATABASE_KIND"] = "postgres"

from app import db, repo  # noqa: E402
from app.plan_generator import generate_plan  # noqa: E402


# ---------------------------------------------------------------- psql-based test adapter
class PsqlCursor(db.Cursor):
    """Sends SQL to psql with the parameters inlined as literals; reads the returned rows as JSON."""

    def __init__(self, dsn):
        super().__init__("postgres", None)
        self.dsn = dsn

    @staticmethod
    def _lit(p):
        if p is None:
            return "NULL"
        if isinstance(p, bool):
            return "TRUE" if p else "FALSE"
        if isinstance(p, (int, float)):
            return repr(p)
        if isinstance(p, datetime):
            return "'" + p.isoformat() + "'::timestamptz"
        if isinstance(p, (dict, list)):
            p = json.dumps(p, ensure_ascii=False)
        return "'" + str(p).replace("'", "''") + "'"

    def _bind(self, sql, params):
        part = sql.split("%s")
        assert len(part) - 1 == len(params or ()), f"parameter count mismatch: {sql}"
        out = part[0]
        for p, next in zip(params or (), part[1:]):
            out += self._lit(p) + next
        return out

    def _psql(self, sql):
        r = subprocess.run(["psql", *self.dsn, "-v", "ON_ERROR_STOP=1", "-At", "-c", sql],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PostgreSQL error:\n{r.stderr}\nSQL: {sql}")
        return r.stdout

    def _lines(self, sql, params):
        q = self._bind(sql, params).strip()
        if q.upper().startswith("SELECT"):
            # FOR UPDATE can't be used in a subquery; the locking test is done separately in the worker test
            inner = q.replace("FOR UPDATE SKIP LOCKED", "").replace("FOR UPDATE", "")
            out = self._psql(f"SELECT COALESCE(json_agg(t), '[]') FROM ({inner}) t")
        elif " RETURNING " in q.upper():
            out = self._psql(f"WITH t AS ({q}) SELECT COALESCE(json_agg(t), '[]') FROM t")
        else:
            self._psql(q)
            return []
        return json.loads(out.strip() or "[]")

    def run(self, sql, params=()):
        self._last = self._lines(sql, params)
        return self

    def fetchall(self):
        return self._last

    def fetchone(self):
        return self._last[0] if self._last else None


# ---------------------------------------------------------------- helpers
ERRORS = []


def check(condition, description):
    print(("  ✓ " if condition else "  ✗ ") + description)
    if not condition:
        ERRORS.append(description)


def wait_error(fn, description):
    try:
        fn()
    except repo.ValidationError as e:
        check(True, f"{description} → rejected: {e}")
        return
    check(False, f"{description} → an error was expected")


def setup():
    if MOD == "psql":
        dsn = ["-h", "/tmp", "-p", "5433", "-U", "postgres", "-d", "test_repo"]
        subprocess.run(["psql", "-h", "/tmp", "-p", "5433", "-U", "postgres", "-c", "DROP DATABASE IF EXISTS test_repo"],
                       check=True, capture_output=True)
        subprocess.run(["psql", "-h", "/tmp", "-p", "5433", "-U", "postgres", "-c", "CREATE DATABASE test_repo"],
                       check=True, capture_output=True)

        @contextmanager
        def transaction():
            yield PsqlCursor(dsn)
        db.transaction = transaction
    elif MOD == "postgres":
        db.create_database()
    print(f"[{MOD}] migrations:")
    n = db.apply_migrations(log=lambda m: print(m))
    check(n >= 1 or MOD == "postgres", "migrations applied")
    check(db.apply_migrations(log=lambda m: None) == 0, "migrations aren't applied twice")


def tests():
    print("\nChannels:")
    form = {"name": "Cosmic Scale", "lang": "tr", "content_kind": "script", "niche": "Space comparisons",
            "style_guide": "Short sentences that spark curiosity.", "brand_name": "Cosmic Scale",
            "accent_color": "#FFD24A", "publish_hours": "19:00, 12.30 19:00", "daily_video": "2", "status": "active"}
    kid = repo.save_channel(form)
    k = repo.channel(kid)
    check(k["name"] == "Cosmic Scale" and k["publish_hours"] == ["12:30", "19:00"], "channel added, times normalized")
    check(k["accent_color"] == "#ffd24a", "color lowercased")
    wait_error(lambda: repo.save_channel({**form, "name": "cosmic scale"}), "second channel with the same name")
    wait_error(lambda: repo.save_channel({**form, "name": "X2", "publish_hours": "25:00"}), "invalid time")
    wait_error(lambda: repo.save_channel({**form, "name": "X3", "accent_color": "yellow"}), "invalid color")
    repo.save_channel({**form, "niche": "Planets"}, channel_id=kid)
    check(repo.channel(kid)["niche"] == "Planets", "channel updated")
    clip = repo.save_channel({**form, "name": "Clip Channel", "content_kind": "clip", "lang": "de"})
    wait_error(lambda: repo.generate_for_channel(clip, generate_plan), "production for a pipeline that isn't ready yet")

    import glob as _glob, json as _json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    examples = sorted(_glob.glob(os.path.join(root, "channels", "*.json")))
    faulty = []
    for path in examples:
        try:
            repo.validate_channel(_json.load(open(path, encoding="utf-8")))
        except Exception as e:
            faulty.append(f"{os.path.basename(path)}: {e}")
    check(not faulty and len(examples) >= 3, f"all {len(examples)} example channel files are valid {faulty}")

    print("\nQueue and worker flow:")
    ids = repo.generate_for_channel(kid, generate_plan, count=2)
    check(len(ids) == 2, "2 videos queued")
    is1 = repo.claim_job()
    check(is1 and is1["id"] == ids[0] and is1["status"] == "generating", "first job claimed")
    check(is1["plan"]["scenes"][0]["type"] == "hook", "plan read as JSON")
    repo.video_done(is1["id"], "videos/1.mp4", {"duration_sec": 38.5, "render_sec": 42.0, "size_mb": 19.5})
    check(repo.video(is1["id"])["status"] == "approval_pending", "production finished → awaiting approval")
    is2 = repo.claim_job()
    status = repo.video_error(is2["id"], "attempt error")
    check(status == "queued", "requeued after the first failure")
    for _ in range(2):
        repo.claim_job()
        status = repo.video_error(is2["id"], "attempt error")
    check(status == "error", f"switched to 'error' status on failure #{repo.MAX_ATTEMPT}")
    repo.retry(is2["id"])
    check(repo.video(is2["id"])["status"] == "queued", "manual retry")
    is3 = repo.claim_job()
    check(repo.recover_on_startup() == 1 and repo.video(is3["id"])["status"] == "queued", "half-finished job recovered")
    check(repo.recover_stuck() == 0, "new job not counted as stuck")

    print("\nApproval and rejection:")
    wait_error(lambda: repo.approve(is1["id"], "", ""), "approval with an empty title")
    slot = repo.approve(is1["id"], "How Many Earths Fit Inside Jupiter?", "description")
    v = repo.video(is1["id"])
    check(v["status"] == "approved" and slot is not None, f"approved, publish: {slot}")
    check(slot.strftime("%H:%M") in ("12:30", "19:00"), "publish time is one of the channel's times")
    wait_error(lambda: repo.approve(is1["id"], "x", ""), "approving the same video twice")
    v2 = repo.claim_job()
    repo.video_done(v2["id"], "videos/2.mp4", {"duration_sec": 38.5, "render_sec": 40.0, "size_mb": 19.0})
    wait_error(lambda: repo.reject(v2["id"], "none", "", True, generate_plan), "invalid reject reason")
    fresh = repo.reject(v2["id"], "audio", "müzik yüksek", True, generate_plan)
    check(repo.video(v2["id"])["status"] == "rejected", "video rejected")
    yv = repo.video(fresh)
    check(yv["status"] == "queued" and yv["source_video_id"] == v2["id"], "a replacement was queued")
    check(yv["plan"]["meta"]["previous_red"]["reason"] == "audio", "reject reason carried into the new plan")
    v3 = repo.claim_job()
    repo.video_done(v3["id"], "videos/3.mp4", {"duration_sec": 38.5, "render_sec": 40.0, "size_mb": 19.0})
    slot2 = repo.approve(v3["id"], "Second", "")
    check(slot2 != slot and slot2 > slot, f"the second approval went to the next free slot: {slot2}")
    events = [o["event"] for o in repo.video_events(v2["id"])]
    check(events[0] == "created" and events[-3:] == ["production_started", "production_finished", "rejected"]
            and "recovered" in events and "repeat_queued" in events, f"event history complete ({len(events)} events)")

    print("\nDaily production and statistics:")
    result = repo.daily_production(generate_plan)
    check(result.get("Cosmic Scale") == 0, f"there are already 2 videos today, nothing missing: {result}")
    tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
    result = repo.daily_production(generate_plan, ref=tomorrow)
    check(result.get("Cosmic Scale") == 2 and "Clip Channel" not in result, f"next day 2 videos added: {result}")
    ist = repo.stats()
    check(ist["approved"] == 2 and ist["rejected"] == 1 and ist["channel_count"] == 2, f"stats: {ist}")
    check(len(repo.approval_queue()) == 0 and len(repo.videos(channel_id=kid)) >= 5, "lists")
    check(len(repo.channels()) == 2 and repo.channels()[0]["approved"] == 2, "channel counters")


def tests_stage2():
    print("\nStage 2 fields:")
    kid = repo.save_channel({"name": "AI Channel", "lang": "de", "content_kind": "script", "accent_color": "#4ade80",
                             "publish_hours": "18:00", "daily_video": "1", "status": "test", "voice_id": "abcDEF123456",
                             "voice_speed": "1,05", "target_duration": "45", "backdrop": "dark", "web_search": "1"})
    k = repo.channel_row(kid)
    check(k["voice_id"] == "abcDEF123456" and abs(k["voice_speed"] - 1.05) < 1e-9 and k["backdrop"] == "dark"
            and k["web_search"] == 1 and k["target_duration"] == 45, "new channel fields saved")
    wait_error(lambda: repo.save_channel({"name": "X9", "lang": "tr", "content_kind": "script", "publish_hours": "18:00",
                                          "voice_speed": "2"}), "invalid speaking rate")
    t = repo.channel_theme(k)
    check(t == {"brand": "AI CHANNEL", "accent": "#4ade80", "source": "", "bg": "dark", "style": "dark", "lang": "de"}, f"theme: {t}")
    [vid] = repo.generate_for_channel(kid)
    v = repo.video(vid)
    check(v["plan"] == {"meta": {}, "scenes": []}, "queued without a plan (the script will be written in the worker)")
    repo.configure_stage(vid, "script")
    check(repo.video(vid)["stage"] == "script", "stage recorded")
    plan = {"meta": {"topic": "Inşallah", "title": "Bu Wort kennt jeder", "description": "x"}, "scenes": [{"type": "hook_title"}]}
    repo.save_plan(vid, plan, {"editor": {"average": 8.4, "passed": True}, "facts": [{"id": "F1"}]})
    v = repo.video(vid)
    check(v["topic"] == "Inşallah" and v["title"] == "Bu Wort kennt jeder" and v["ai_notes"]["editor"]["average"] == 8.4,
            "plan, topic, title and notes saved")
    plan2 = {"meta": {}, "scenes": [{"type": "hook_title", "say": "Rusya'nın bir parçası Rusya'ya değmiyor."},
                                    {"type": "map_story", "say": "x"}, {"type": "outro", "say": "Last."}]}
    repo.save_plan(vid, plan2, {"editor": {"average": 8.0, "passed": True}})
    sy = repo.last_structures(kid)
    check(sy == ['opening: "Rusya\'nın bir parçası Rusya\'ya değmiyor." | scenes: hook_title > map_story > outro']
            and repo.last_structures(kid, exclude=vid) == [], f"the structure of the channel's recent videos is read: {sy}")
    repo.save_plan(vid, plan, {"editor": {"average": 8.4, "passed": True}, "facts": [{"id": "F1"}]})
    repo.save_api(vid, kid, {"provider": "anthropic", "step": "script", "model": "claude-sonnet-5-5", "input": 9000,
                               "output": 2500, "cost_usd": 0.043, "duration_sec": 21.5})
    repo.save_api(vid, kid, {"provider": "elevenlabs", "step": "audio_1", "model": "eleven_multilingual_v2",
                               "chars": 120, "cost_usd": 0.012})
    repo.save_api(vid, kid, {"provider": "anthropic", "step": "editor", "success": 0, "error": "529"})
    check(abs(repo.video(vid)["cost_usd"] - 0.055) < 1e-9 and len(repo.video_api_calls(vid)) == 3,
            "API calls recorded, video cost totalled")
    m = repo.cost_summary()
    check(abs(m["today"] - 0.055) < 1e-9 and abs(m["bu_ay"] - 0.055) < 1e-9, f"cost summary: {m}")
    check(repo.last_topics(kid) == ["Inşallah"], "recent topics list")
    is_ = repo.claim_job()
    while is_ and is_["id"] != vid:
        repo.video_error(is_["id"], "test", repeat=False)
        is_ = repo.claim_job()
    repo.video_done(vid, "video_x.mp4", {"duration_sec": 30, "render_sec": 20, "size_mb": 10})
    check(repo.video(vid)["stage"] == "", "stage cleared when production finished")
    fresh = repo.reject(vid, "audio", "zu schnell", True)
    ob = repo.previous_info(repo.video(fresh))
    check(ob["reason"] == "audio" and ob["not"] == "zu schnell" and ob["topic"] == "Inşallah"
            and ob["notes"]["facts"] == [{"id": "F1"}], "rejection info and old notes are read on regeneration")
    is2 = repo.claim_job()
    repo.video_error(is2["id"], "permanent", repeat=False)
    repo.retry(is2["id"], reset_plan=True)
    check(repo.video(is2["id"])["plan"] == {"meta": {}, "scenes": []}, "retry by resetting the script")


def tests_cost():
    print("\nTopic pool and free quota:")
    kid = repo.save_channel({"name": "Pool Channel", "lang": "tr", "content_kind": "script", "publish_hours": "18:00"})
    h = repo.TopicPool(kid)
    check(h.take(lambda c: True) is None, "empty pool returns None")
    h.add([({"topic": "Scale A", "angle": "x"}, 7.5), ({"topic": "Scale B", "angle": "y"}, 8.1),
            ({"topic": "Scale C", "angle": "z"}, 6.0)])
    check(repo.pool_count(kid) == 3, "3 candidates entered the pool")
    c = h.take(lambda c: c["topic"] != "Scale B")
    check(c["topic"] == "Scale A" and repo.pool_count(kid) == 1,
            "the highest-scoring suitable candidate was taken, the unsuitable one was consumed too")
    check(repo.TopicPool(kid, fresh_day=-1).take(lambda c: True) is None, "stale candidate not used")
    repo.save_api(None, kid, {"provider": "google", "step": "audio_1", "model": "tr-TR-Chirp3-HD-Charon", "chars": 480})
    repo.save_api(None, kid, {"provider": "google", "step": "audio_2", "model": "x", "chars": 20, "success": 0})
    check(repo.monthly_chars("google") == 480, "this month's Google character usage counted")


def tests_cancel():
    print("\nCancel, delete and bulk actions:")
    kid = repo.save_channel({"name": "Cancel Channel", "lang": "tr", "content_kind": "script", "publish_hours": "18:00"})
    a, b, c_ = repo.generate_for_channel(kid, count=3)
    check(repo.cancel(a) == "cancel" and repo.video(a)["status"] == "cancel", "queued video was cancelled immediately")
    is_ = repo.claim_job()
    while is_ and is_["id"] != b:
        repo.video_error(is_["id"], "test", repeat=False)
        is_ = repo.claim_job()
    check(repo.cancel(b) == "requested" and repo.is_cancel_requested(b) and repo.video(b)["status"] == "generating",
            "cancel request left on the video in production")
    repo.video_cancel_cancelled(b, "render")
    v = repo.video(b)
    check(v["status"] == "cancel" and not v["cancel_requested"], "video became 'cancelled' when the worker stopped it, the flag was cleared")
    wait_error(lambda: repo.cancel(b), "a cancelled video can't be cancelled again")
    repo.retry(b)
    check(repo.video(b)["status"] == "queued", "cancelled video queued again")
    t, h, d = repo.bulk_transaction([b, c_], "cancel")
    check(t == 2 and not h, "bulk cancel")
    t, h, d = repo.bulk_transaction([a, b, 999999], "delete")
    check(t == 2 and len(h) == 1 and repo.video(a) is None and repo.video(b) is None, f"bulk delete (skipped: {h})")
    check(repo.videos(search=f"#{c_}")[0]["id"] == c_, "search by number")
    oz = repo.channel_summaries()
    check(oz[kid]["total"] == 1, f"channel summary: {oz[kid]}")
    check("today_produced" in repo.stats(), "produced-today count")

    print("\nRequest and daily production rule:")
    kid2 = repo.save_channel({"name": "Daily Channel", "lang": "tr", "content_kind": "script", "publish_hours": "18:00",
                              "status": "active", "daily_video": "2", "foreign_voice": "de-DE-ConradNeural"})
    check(repo.channel_row(kid2)["foreign_voice"] == "de-DE-ConradNeural", "foreign-word voice saved")
    wait_error(lambda: repo.save_channel({"name": "Bad", "lang": "tr", "content_kind": "script", "publish_hours": "18:00",
                                          "foreign_voice": "abc"}), "invalid foreign voice")
    [v1] = repo.generate_for_channel(kid2, request="Explain the peregrine falcon")
    check(repo.video(v1)["request"] == "Explain the peregrine falcon", "video request saved")
    with db.transaction() as c:
        c.run("UPDATE videos SET status = 'approval_pending' WHERE id = %s", (v1,))
    s_ = repo.daily_production()
    check(s_.get("Daily Channel") == -1, f"channel with a video awaiting approval skipped in daily production: {s_}")
    with db.transaction() as c:
        c.run("UPDATE videos SET status = 'approved' WHERE id = %s", (v1,))
    s_ = repo.daily_production()
    check(s_.get("Daily Channel") == 1, f"missing video added once nothing was awaiting approval: {s_}")


def delete_tests_channel():
    print("\nChannel deletion:")
    kid = repo.save_channel({"name": "Channel To Delete", "lang": "tr", "content_kind": "script",
                             "publish_hours": "18:00", "status": "test"})
    v1, v2 = repo.generate_for_channel(kid, count=2)
    with db.transaction() as c:
        c.run("UPDATE videos SET file = 'videos/delete1.mp4' WHERE id = %s", (v1,))
        c.run("INSERT INTO api_calls (video_id, channel_id, provider, step) VALUES (%s, %s, 'x', 'y')",
                   (v1, kid))
    wait_error(lambda: repo.delete_channel(kid, "wrong name"), "deleting a channel with the wrong confirmation name")
    is_ = repo.claim_job()
    while is_ and is_["id"] not in (v1, v2):
        repo.video_done(is_["id"], "videos/x.mp4", {"duration_sec": 1, "render_sec": 1, "size_mb": 1})
        is_ = repo.claim_job()
    wait_error(lambda: repo.delete_channel(kid, "Channel To Delete"), "deleting a channel while a video is in production")
    repo.video_error(is_["id"], "dur")
    files = repo.delete_channel(kid, "  channel to delete ")
    check(repo.channel(kid) is None and repo.video(v1) is None and repo.video(v2) is None,
            "channel and its videos deleted")
    check("videos/delete1.mp4" in files, f"files to delete returned: {files}")
    with db.transaction() as c:
        n = c.value("SELECT COUNT(*) FROM api_calls WHERE step = 'y' AND channel_id IS NULL AND video_id IS NULL")
    check(n == 1, "cost record kept (channel link removed)")


if __name__ == "__main__":
    setup()
    tests()
    tests_stage2()
    tests_cost()
    tests_cancel()
    delete_tests_channel()
    print(f"\n{'ALL TESTS PASSED' if not ERRORS else str(len(ERRORS)) + ' TESTS FAILED'} [{MOD}]")
    sys.exit(1 if ERRORS else 0)
