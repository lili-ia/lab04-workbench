import pytest

from tests.fake_service import build_fake_service


@pytest.fixture
def service(tmp_path):
    return build_fake_service(tmp_path)
