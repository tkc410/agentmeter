"""warn -> stop -> stop_with_summary, and the run statuses they produce."""
from agentmeter import SUMMARY_PROMPT
from tests.conftest import make_meter, search
from tests.test_detectors import LOOP_QUERIES


def test_action_warn_never_stops():
    m = make_meter(detectors={"loop": {"action": "warn"}})
    acts = [search(m, q).action for q in LOOP_QUERIES + LOOP_QUERIES[:2]]
    assert "stop" not in acts and acts.count("warn") >= 2       # warned at 4, then again when it trips
    assert m.trip is None
    r = m.finish("answer", write=False)
    assert r["status"] == "warned_then_completed"


def test_action_stop_denies_everything_after():
    m = make_meter()
    for q in LOOP_QUERIES:
        search(m, q)
    d1, d2 = m.allow_next(), m.allow_next()
    assert not d1.allow and d1.action == "stop" and d1.note is None
    assert not d2.allow
    assert m.finish(write=False)["status"] == "stopped:loop"


def test_action_stop_with_summary_allows_exactly_one_final_call():
    m = make_meter(detectors={"loop": {"action": "stop_with_summary"}})
    acts = [search(m, q) for q in LOOP_QUERIES]
    d = acts[-1]
    assert d.action == "stop_with_summary" and not d.allow
    assert d.note == SUMMARY_PROMPT.format(reason=m.trip.reason)
    final = m.model_call("mock-large", 5_000, 200, final=True)
    assert final.events == []                    # not evaluated: the summary call cannot re-trip
    assert m.allow_next().action == "stop"       # and there is no second one
    r = m.finish("partial answer", write=False)
    assert r["status"] == "stopped:loop" and r["final_answer"] == "partial answer"
    assert r["steps"][-1]["final"] is True and r["totals"]["usd"] > r["trip"]["spent_usd"]


def test_warn_note_is_delivered_once():
    m = make_meter()
    for q in LOOP_QUERIES[:4]:
        d = search(m, q)
    assert d.action == "warn" and "4 times" in d.note
    m.model_call("mock-large", 1000, 10)
    assert m.allow_next().action == "continue"


def test_observe_mode_records_would_trip_but_never_stops():
    m = make_meter(enforce=False)
    acts = [search(m, q).action for q in LOOP_QUERIES * 2]
    assert set(acts) == {"continue"}
    r = m.finish(write=False)
    assert r["status"] == "completed" and r["trip"] is None
    assert r["would_trip"]["detector"] == "loop" and r["would_trip"]["at_step"] == 5


def test_invalid_action_rejected():
    import pytest
    with pytest.raises(ValueError):
        make_meter(detectors={"loop": {"action": "explode"}})
