"""Compare both auditors on the original eight cases without writing to evidence."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import unittest

from check_evidence import audit

ROOT = Path(__file__).resolve().parents[1]
baseline = ROOT / 'evidence/auditor-baseline/check_evidence-v1.1.py.txt'
namespace = {'__name__': 'archived_checker', '__file__': str(baseline)}
exec(compile(baseline.read_text(), str(baseline), 'exec'), namespace)
spec = importlib.util.spec_from_file_location('source_consistency_cases', ROOT / 'tests/test_evidence_sources.py')
cases = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cases)
summary = {'baseline_sha256': hashlib.sha256(baseline.read_bytes()).hexdigest(), 'runs': {}}
current_version = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
for version, checker, expected_failures in [('1.1.0', namespace['audit'], 8),
                                            (current_version, audit, 0)]:
    cases.audit = checker
    output = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(cases.SourceConsistencyTest)
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    counts = {'tests': result.testsRun, 'failures': len(result.failures),
              'errors': len(result.errors)}
    if counts != {'tests': 8, 'failures': expected_failures, 'errors': 0}:
        raise SystemExit(f'Unexpected results for checker {version}: {counts}\n' + output.getvalue())
    summary['runs'][version] = counts
print(json.dumps(summary))
