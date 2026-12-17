import hashlib
import io

import pytest
from PIL import Image

from pact.platform import cpu_demo, inputs


def test_invalid_pixels_rejected_before_model_load(monkeypatch):
    monkeypatch.setattr(cpu_demo, 'load', lambda: pytest.fail('model touched'))
    with pytest.raises(inputs.InputError):
        cpu_demo.predict(b'bad')


def test_no_network_on_missing_or_corrupt_model(tmp_path, monkeypatch):
    monkeypatch.setattr(cpu_demo, 'WEIGHTS', tmp_path / 'weights')
    with pytest.raises(cpu_demo.Unavailable):
        cpu_demo.checked()
    cpu_demo.WEIGHTS.write_bytes(b'corrupt')
    with pytest.raises(cpu_demo.Unavailable):
        cpu_demo.checked()


def test_cpu_inference_and_counterfactuals():
    if not cpu_demo.WEIGHTS.exists():
        pytest.skip('prepare offline model first')
    pytest.importorskip('torchvision')
    pixels = inputs.samples()[0][1]
    result = cpu_demo.predict(pixels)
    assert result['device'] == 'cpu'
    assert len(result['predictions']) == 5
    assert len(result['drops']) == 16
    assert all(-1 <= x <= 1 for x in result['drops'])
    assert 0 < sum(x['probability'] for x in result['predictions']) <= 1.00001
    assert result['weights'] == hashlib.sha256(cpu_demo.WEIGHTS.read_bytes()).hexdigest()
    assert result['model_ms'] > 0
    assert Image.open(io.BytesIO(cpu_demo.base64.b64decode(result['crop']))).size == (224, 224)
