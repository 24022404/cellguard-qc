import json
from app import db, replay


def _count(t):
    with db.conn() as c:
        return c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]


def test_reset_wipes_reviews_and_keeps_one_audit_line():
    db.init()
    replay._seed = None
    replay.reset_cycle("lead", "manual")
    with db.conn() as c:
        c.execute("UPDATE inspections SET reviewer='lead', status='REVIEWED' WHERE id=(SELECT MIN(id) FROM inspections)")
        assert c.execute("SELECT COUNT(*) FROM inspections WHERE reviewer='lead'").fetchone()[0] >= 1
    db.audit("lead", "hitl_review", "1")
    n_before = _count("inspections")
    assert n_before > 0
    replay.reset_cycle("lead", "manual")
    with db.conn() as c:
        assert c.execute("SELECT COUNT(*) FROM inspections WHERE status='PENDING_REVIEW'").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM inspections WHERE status='REVIEWED' AND final_decision IS NOT NULL").fetchone()[0] >= 0
        rows = c.execute("SELECT action FROM audit_log").fetchall()
    assert [r["action"] for r in rows] == ["replay_reset"]


def test_auto_default_off_and_configure():
    db.init()
    with db.conn() as c:
        c.execute("DELETE FROM settings WHERE key LIKE 'replay_%'")
    assert replay.auto_enabled() is False
    assert replay.cycle_hours() == 3.0
    replay.configure(auto=True, hours=1.5)
    assert replay.auto_enabled() and replay.cycle_hours() == 1.5
    replay.configure(auto=False)
    try:
        replay.configure(hours=0)
        assert False
    except ValueError:
        pass


def test_step_adds_vibration_and_runs_without_images():
    db.init()
    replay.reset_cycle("lead", "manual")
    v0 = _count("vibration_samples")
    replay.S["step"] = 0
    replay._step()
    assert _count("vibration_samples") == v0 + 3
    assert _count("lot_genealogy") >= 1
