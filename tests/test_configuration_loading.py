"""Phase 10A.5.1: settings come from the settings file before the app is built, and process variables still win.

Each test starts a fresh Python process whose environment has none of the security variables (nor the suite's own
RATE_LIMITS=off and ALLOW_REGISTRATION=true), so only the test file can configure it. The app is used without its
startup hook, so nothing touches a database. Before the fix, the API documentation was served and every Host header
accepted when these settings were only in the file.
"""
import json
import os
import subprocess
import sys

from app.db import ROOT

SECURITY = ("APP_ENV", "ALLOW_REGISTRATION", "LATELIER_INSTANCE", "ALLOWED_HOSTS", "RATE_LIMITS", "LATELIER_ENV_FILE")
PROBE = r'''
import json
from fastapi.testclient import TestClient
from app import settings
from app.main import app
site, other = TestClient(app, base_url="http://latelier.example.com"), TestClient(app, base_url="http://evil.example")
print(json.dumps({"environment": settings.environment(), "registration_open": settings.registration_open(),
    "docs": site.get("/docs").status_code, "openapi": site.get("/openapi.json").status_code, "redoc": site.get("/redoc").status_code,
    "health": site.get("/health").json(), "foreign_host": other.get("/health").status_code,
    "sign_in": [site.post("/auth/login", json={}).status_code for _ in range(3)]}))
'''
PRODUCTION = ["APP_ENV=production", "ALLOW_REGISTRATION=false", "LATELIER_INSTANCE=live",
              "ALLOWED_HOSTS=latelier.example.com", "RATE_LIMITS=login=2/60"]


def probe(tmp_path, lines, **process):
    settings_file = tmp_path / "test.env"
    settings_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in SECURITY and not k.startswith("DB_")}
    env.update(LATELIER_ENV_FILE=str(settings_file), **process)
    done = subprocess.run([sys.executable, "-c", PROBE], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_settings_file_alone_configures_production(tmp_path):
    seen = probe(tmp_path, PRODUCTION)
    assert seen["environment"] == "production" and seen["registration_open"] is False
    assert (seen["docs"], seen["openapi"], seen["redoc"]) == (404, 404, 404)
    assert seen["health"] == {"status": "ok", "mode": "live", "environment": "production"}
    assert seen["foreign_host"] == 400
    assert seen["sign_in"] == [422, 422, 429]  # invalid bodies still count; the third is over the limit


def test_process_variables_win_over_the_file(tmp_path):
    seen = probe(tmp_path, PRODUCTION, APP_ENV="development", LATELIER_INSTANCE="rehearsal", ALLOWED_HOSTS="latelier.example.com,evil.example")
    assert seen["environment"] == "development" and seen["docs"] == 200
    assert seen["health"]["mode"] == "rehearsal"
    assert seen["foreign_host"] == 200  # the process allows evil.example; the file did not
    assert seen["sign_in"] == [422, 422, 429]  # RATE_LIMITS, set only in the file, still applies


def test_without_a_file_the_defaults_apply(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in SECURITY and not k.startswith("DB_")}
    env["LATELIER_ENV_FILE"] = str(tmp_path / "missing.env")
    done = subprocess.run([sys.executable, "-c", PROBE], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert seen["environment"] == "development" and seen["docs"] == 200 and seen["foreign_host"] == 200
