"""The API tests run on their own data folder (never data/) and never read
or write the real api_keys.txt."""
import os
import tempfile

os.environ["JOBFINDER_DATA_DIR"] = tempfile.mkdtemp(prefix="jobfinder-web-tests-")

import pytest  # noqa: E402


@pytest.fixture()
def client(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from backend.app import core  # noqa: F401 - puts the repository (jobfinder) on the path
    from jobfinder import store
    monkeypatch.setattr(store, "SECRETS_FILE", tmp_path / "api_keys.txt")  # no real key read or written
    from backend.app.main import app

    def clean():  # an empty first folder, no other folder, no setting saved
        store.open_folder("main")
        for f in store.folders():
            if f["id"] != "main":
                store.delete_folder(f["id"])
        store.wipe_session_data()
        with store.GlobalSession() as s:
            s.query(store.OfferMark).delete()
            s.query(store.Setting).delete()
            s.commit()
    clean()
    with TestClient(app) as c:  # the app's start: the folder used last, with its results
        yield c
    clean()
