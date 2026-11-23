"""One real server for the system tests (starting one loads the embedding model: about a minute), shared by the
session. Tests that need their own settings start their own short-lived server (Server(..., kb=False))."""
import shutil
import tempfile
import uuid
from pathlib import Path

import pytest

from tests.system.harness import SEED_ADMIN, Browser, FakeOpenAI, Server, server_env

ADMIN = "admin@example.com"
PASSWORD = "correct-horse-battery"


def pytest_collection_modifyitems(items):
    for item in items:
        if "tests/system" in item.nodeid.replace("\\", "/"):
            item.add_marker(pytest.mark.system)


class System:
    def __init__(self):
        self._ip = 0
        self.data = Path(tempfile.mkdtemp(prefix="umsys-"))
        self.fake = FakeOpenAI()
        self.server = Server(self.data, server_env(self.data, self.fake))
        try:
            self.server.start()
            self.server.run_script(SEED_ADMIN.format(email=ADMIN, password=PASSWORD))
            self.admin = self.browser()
            self.admin.login(ADMIN, PASSWORD)
        except BaseException:                  # never leave a server running when setup fails
            self.close()
            raise

    @property
    def base(self):
        return self.server.base

    def browser(self, ip=None) -> Browser:
        self._ip += 1
        return Browser(self.base, ip or f"10.0.{self._ip // 250}.{self._ip % 250 + 1}")   # each "person" its own IP

    def partner(self, name="Partner"):
        """An account created the production way (Admin console), signed in from its own browser."""
        email = f"{name.lower().replace(' ', '.')}-{uuid.uuid4().hex[:6]}@example.com"
        r = self.admin.post("/api/admin/users", json={"email": email, "name": name, "password": PASSWORD})
        assert r.status_code == 200, r.text
        b = self.browser()
        user = b.login(email, PASSWORD)
        return b, user

    def restart(self):
        """Stop the process and start it again on the same port, data and settings (a redeploy)."""
        self.server.stop()
        self.server.start()

    def close(self):
        self.server.stop()
        self.fake.close()
        shutil.rmtree(self.data, ignore_errors=True)


@pytest.fixture(scope="session")
def system():
    s = System()
    try:
        yield s
    except Exception:
        print(s.server.tail(120))
        raise
    finally:
        s.close()


@pytest.fixture(autouse=True)
def _fake_reset(request):
    if "system" in request.fixturenames:
        request.getfixturevalue("system").fake.reset()
    yield
