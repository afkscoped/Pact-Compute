"""Real-hardware regression for the Windows GTX 1650 ResNet forward pass."""
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest


class ResNetTrainingTest(unittest.TestCase):
    def test_first_loss_is_finite_on_windows_gtx1650(self):
        if sys.platform != 'win32':
            self.skipTest('native Windows regression')
        try:
            import torch
        except ImportError:
            self.skipTest('requires CUDA PyTorch')
        if not torch.cuda.is_available() or torch.cuda.get_device_name(0) != 'NVIDIA GeForce GTX 1650':
            self.skipTest('requires a physical GTX 1650')
        with tempfile.TemporaryDirectory() as directory:
            params = {'epochs': 1, 'steps_per_epoch': 1, 'batch_size': 8, 'image_size': 96}
            result = subprocess.run(
                [sys.executable, '-c', 'import torch; torch.manual_seed(42); '
                 'from pact.platform.workloads.resnet_train import main; main()'],
                env={**os.environ, 'PACT_WORKDIR': directory, 'PACT_PARAMS': json.dumps(params)},
                text=True, capture_output=True, timeout=90)
            self.assertEqual(result.returncode, 0, result.stderr)
            events = [json.loads(line) for line in result.stdout.splitlines() if line.startswith('{"pact":')]
            self.assertTrue(math.isfinite(next(e['loss'] for e in events if e['pact'] == 'progress')))
