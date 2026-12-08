"""Release import paths and frame-transform identity in a physical replay."""
from pathlib import Path
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from evert_disturbance_v2.common import configure_runtime_imports, registry_path
from evert_disturbance_v2.worker import FRAME_HELPER, Rejected, frame_transform


class RuntimePathTests(unittest.TestCase):
    def test_override_order_and_registry(self):
        roots = ["/one", "/two"]
        env = {"EVERT_RUNTIME_PATH": os.pathsep.join(roots), "RPCL_V2_REGISTRY": "/registry.py"}
        with patch.dict(os.environ, env), patch.object(sys, "path", list(sys.path)):
            configure_runtime_imports(["/default"])
            configure_runtime_imports(["/other-stage-default"])
            self.assertEqual(sys.path[:2], roots)
            self.assertEqual(sys.path.count("/one"), 1)
            self.assertNotIn("/other-stage-default", sys.path)
            self.assertEqual(registry_path(), "/registry.py")

    def test_verify_the_imported_frame_transform(self):
        with tempfile.TemporaryDirectory() as tmp:
            external = Path(tmp) / FRAME_HELPER.name
            shutil.copyfile(FRAME_HELPER, external)
            with patch.dict(os.environ, {"EVERT_RUNTIME_PATH": tmp}), patch.object(sys, "path", list(sys.path)), patch.dict(sys.modules):
                sys.modules.pop(FRAME_HELPER.stem, None)
                configure_runtime_imports()
                transform = frame_transform()
                self.assertEqual(Path(transform.__code__.co_filename).resolve(), external.resolve())
                external.write_bytes(external.read_bytes() + b"\n# different revision\n")
                with self.assertRaisesRegex(Rejected, "FRAME_TRANSFORM_DIFFERS_FROM_RECORDED_SOURCE"):
                    frame_transform()
