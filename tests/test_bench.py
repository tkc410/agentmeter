from bench.run_bench import format_table, main, run_bench


def test_bench_saves_money_with_zero_false_trips():
    b = run_bench()
    assert b["false_trips"] == 0 and b["healthy_cases"] == 2
    assert b["all_as_expected"]
    assert b["failures_stopped_as_expected"] == b["failure_cases"] == 5
    assert b["saved_usd"] > 5 and b["metered_usd"] < b["unmetered_usd"]
    rows = {r["scenario"]: r for r in b["rows"]}
    assert rows["healthy"]["saved_usd"] == 0 and rows["healthy"]["stopped_at"] is None
    assert rows["context_blowup"]["stopped_at"] == 9
    table = format_table(b)
    assert "false trips: 0 (healthy runs: 2)" in table and "search_loop" in table


def test_bench_cli_exit_code(isolated_receipts, capsys):
    assert main([]) == 0
    assert (isolated_receipts / "bench.json").exists()
    assert "dollars saved" in capsys.readouterr().out
