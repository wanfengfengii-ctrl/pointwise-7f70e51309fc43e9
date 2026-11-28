"""Run this project's full unittest suite and the menu sample support checks."""
import sys
import unittest


def run_sample_checks() -> bool:
    try:
        from samples.menu_requests import check_samples
        observed = check_samples()
    except Exception as error:  # noqa: BLE001 - 核验失败须以非零退出反映
        print(f'SAMPLE CHECK FAIL {error!r}')
        return False
    print(f'SAMPLE CHECK sheets={sorted(observed)} result=PASS')
    return True


def main():
    suite = unittest.defaultTestLoader.discover('tests', top_level_dir='.')
    if suite.countTestCases():
        result = unittest.TextTestRunner(verbosity=2).run(suite)
    else:
        print('No tests discovered in tests/', file=sys.stderr)
        result = unittest.TestResult()
    for status, failed_cases in (
        ('FAIL', (test for test, _ in result.failures)),
        ('ERROR', (test for test, _ in result.errors)),
        ('UNEXPECTED_SUCCESS', result.unexpectedSuccesses),
    ):
        for test in failed_cases:
            print(f'{status} {test.id()}')
    tests_ok = result.testsRun > 0 and result.wasSuccessful()
    samples_ok = run_sample_checks()
    print(f'TEST SUMMARY total={result.testsRun} failures={len(result.failures)} '
          f'errors={len(result.errors)} skipped={len(result.skipped)} '
          f'expected_failures={len(result.expectedFailures)} '
          f'unexpected_successes={len(result.unexpectedSuccesses)} '
          f'result={"PASS" if tests_ok else "FAIL"}')
    return 0 if tests_ok and samples_ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
