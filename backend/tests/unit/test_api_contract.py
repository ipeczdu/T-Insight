"""docs/api-contract.yaml must match the running code (doc chapter 9)."""

from pathlib import Path

import yaml

from app.config import Settings
from app.main import create_app

CONTRACT = Path(__file__).resolve().parents[3] / "docs" / "api-contract.yaml"


def test_openapi_contract_is_up_to_date():
    settings = Settings(api_token="x", enable_mock_api=False)
    current = create_app(settings).openapi()
    committed = yaml.safe_load(CONTRACT.read_text())
    assert committed == current, "API changed: run `python ../scripts/export_openapi.py`"
