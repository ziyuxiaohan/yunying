"""DB tests opt in to a disposable linlin_test_* namespace; never truncate application tables."""

import os
from uuid import uuid4

if os.environ.get("RUN_DB_TESTS") == "1":
    os.environ["APP_DB_SCHEMA"] = "linlin_test_" + uuid4().hex[:16]
