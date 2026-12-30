import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def _custom(request):
    if "recorder_mock" in request.fixturenames:  # must start before Home Assistant
        request.getfixturevalue("recorder_mock")
    request.getfixturevalue("enable_custom_integrations")
