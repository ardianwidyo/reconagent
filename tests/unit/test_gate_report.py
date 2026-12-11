import math

from reconagent.gate.report import GateScenarioResult, build_report


def result(kind="rounding", detected=True, found=True, error=None, seconds=1.0):
    return GateScenarioResult(
        label=f"s1-{kind or 'clean'}", scenario_id="scn_00000000", seed=1,
        injected=(kind,) if kind else (), detected=detected, expected_hint_found=found,
        found_hints=(), duration_s=seconds, scanned_bytes=10, error=error,
    )


def clean(detected=False):
    return result(kind=None, detected=detected, found=True)


def thirty(missing_hints=0, undetected=0):
    return [
        result(found=i >= missing_hints, detected=i >= undetected) for i in range(30)
    ]


def test_passes_with_all_detected_and_28_hints():
    report = build_report((1,), [*thirty(missing_hints=2), *[clean()] * 5])
    assert report.passed
    assert report.summary.expected_hints_found == 28
    assert report.summary.expected_hints_required == 28


def test_fails_below_hint_threshold_or_on_undetected_or_false_alarm():
    assert not build_report((1,), [*thirty(missing_hints=3), clean()]).passed
    assert not build_report((1,), [*thirty(undetected=1), clean()]).passed
    assert not build_report((1,), [*thirty(), clean(detected=True)]).passed


def test_hint_threshold_scales_with_scenario_count():
    report = build_report((1,), [result(), result(), result(), clean()])
    assert report.summary.expected_hints_required == math.ceil(3 * 28 / 30)


def test_failed_scenarios_stay_in_the_report():
    broken = result(detected=False, found=False, error="warehouse side: boom")
    report = build_report((1,), [broken, clean()])
    assert not report.passed and report.results[0].error
    assert report.summary.errors == 1


def test_slow_scenarios_are_counted():
    report = build_report((1,), [result(seconds=121.0), clean()])
    assert report.summary.slow_scenarios == 1
    assert report.passed


def test_empty_run_does_not_pass():
    assert not build_report((), []).passed
