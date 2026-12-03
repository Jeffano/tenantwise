from evals.run_evals import parse_verdict


def test_parse_verdict_handles_reasoning_before_json():
    v = parse_verdict('Checking claims first. {"faithful": true, "key_facts_covered": 2, "refused": false, "reason": "ok"}')
    assert v["faithful"] is True and v["key_facts_covered"] == 2


def test_parse_verdict_flags_unreadable_output():
    assert parse_verdict("no json here")["unparseable"] is True