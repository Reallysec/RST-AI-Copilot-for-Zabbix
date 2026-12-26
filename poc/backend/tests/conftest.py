# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Make the `backend` package importable as `backend.*` from the tests.

The poc backend uses relative imports (`from . import license_state`), so the
tests import it package-qualified. We add the repo's `poc/` dir to sys.path so
`import backend.main` etc. resolve.
"""
import os
import sys

_POC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # tests -> backend -> poc
if _POC not in sys.path:
    sys.path.insert(0, _POC)

# Keep per-install runtime state out of the checkout: the solutions store would
# otherwise land in poc/state/.
import tempfile

_TMP_STATE = tempfile.mkdtemp(prefix="rst-test-state-")
os.environ.setdefault("RST_SOLUTIONS_DB", os.path.join(_TMP_STATE, "solutions.db"))
os.environ.setdefault("RST_USER_DB", os.path.join(_TMP_STATE, "users.db"))


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _public_dns(monkeypatch):
    """IM webhooks resolve their host at send time (notify/egress.py). Tests must
    not touch real DNS: official hosts resolve to a public documentation-free IP."""
    from backend.notify import egress

    async def _resolve(host, port):
        return ["93.184.216.34"]

    monkeypatch.setattr(egress, "_resolve", _resolve)
