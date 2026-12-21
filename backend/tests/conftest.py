"""Shared test configuration.

Unit tests need nothing external. Integration tests need PostgreSQL via TEST_DATABASE_URL
(e.g. postgresql+psycopg://tinsight:tinsight@localhost:5432/tinsight_test); they are skipped
otherwise. scripts/run-backend-tests.sh starts a throwaway database automatically.
"""

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="tinsight-test-"))

os.environ.setdefault("TINSIGHT_API_TOKEN", "test-token")
os.environ["TINSIGHT_ENVIRONMENT"] = "test"
os.environ["TINSIGHT_SCHEDULER_ENABLED"] = "false"
os.environ["TINSIGHT_ENABLE_MOCK_API"] = "true"
os.environ["TINSIGHT_STORAGE_BACKEND"] = "local"
os.environ["TINSIGHT_STORAGE_LOCAL_ROOT"] = str(_TMP / "storage")
os.environ["TINSIGHT_IMPORT_WATCH_ROOT"] = str(_TMP / "inbox")
os.environ["TINSIGHT_DATABASE_POOL_SIZE"] = "2"
# PGlite (used by scripts/run-backend-tests.sh) shares one backend between connections.
os.environ.setdefault("TINSIGHT_DATABASE_DISABLE_PREPARED_STATEMENTS", "true")
if os.environ.get("TEST_DATABASE_URL"):
    os.environ["TINSIGHT_DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]

FIXTURES = Path(__file__).parent / "fixtures"
TMP_ROOT = _TMP
