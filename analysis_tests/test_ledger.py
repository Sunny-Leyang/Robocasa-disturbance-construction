from pathlib import Path
import tempfile
import unittest

from rpcl_batch_orchestrator import Ledger, REQUIRED, STAGES


class LedgerFixtureTest(unittest.TestCase):
    def test_completed_stages_survive_reopen_without_execution(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            ledger = Ledger(root)
            job = ledger.register(
                {"output": str(root / "fixture"), "execution_id": "fixture"},
                admit=lambda spec: None,
            )

            def handlers(stage):
                def execute(spec, directory, done, lease):
                    files = {}
                    for key in REQUIRED[stage]:
                        path = directory / key
                        path.write_text(key)
                        files[key] = path
                    return files, {}

                def validate(spec, files, done):
                    self.assertEqual(set(files), REQUIRED[stage])

                return dict(admit=lambda spec: None, execute=execute,
                            recover=lambda *args: None, validate=validate)

            for stage in STAGES:
                ledger.advance(job, stage, **handlers(stage), max_attempts=1)
            reopened = Ledger(root)
            self.assertEqual(set(reopened.checked_completed(job)), set(STAGES))
            for stage in STAGES:
                callbacks = handlers(stage)
                callbacks["execute"] = lambda *args: self.fail("reexecuted stage")
                reopened.advance(job, stage, **callbacks, max_attempts=1)
            self.assertEqual(len(reopened.attempts(job)), len(STAGES))
