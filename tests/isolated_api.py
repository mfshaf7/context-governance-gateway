"""Load the API factory without booting the default app against operator storage."""
import atexit
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cgg_api.runtime import RuntimeSettings

# Importing the ASGI entry point constructs a default app before unittest's
# setUp runs. Keep this instance local even when the shell has service settings.
_workspace = TemporaryDirectory(prefix="cgg-test-app-")
atexit.register(_workspace.cleanup)
with patch.object(RuntimeSettings, "from_env", return_value=RuntimeSettings(root=Path(_workspace.name))):
    from cgg_api.app import RefinementAssistRequest, create_app

__all__ = ["RefinementAssistRequest", "create_app"]
