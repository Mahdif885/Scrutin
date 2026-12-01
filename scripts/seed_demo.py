"""Populate a running instance with demo data through the public API.

    python scripts/seed_demo.py --url http://localhost:8000 --admin admin --password Admin@12345

Creates 3 candidates, 5 voters (voter1..voter5 / Password@123) and opens the election.
If the admin still has its initial password, the script asks for a new one first
(or pass it with --new-admin-password). Demo voters are created without a forced
password change; add --voters-must-change to require it.
"""
import argparse
import getpass
import json
import sys
import time
import urllib.error
import urllib.request


def call(base, path, method="GET", body=None, token=None):
    req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body else None)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def wait_until_ready(base, timeout=120):
    """The backend needs a few seconds after `docker compose up` (MongoDB + contract deployment)."""
    deadline = time.time() + timeout
    print(f"Waiting for the backend at {base} ...", end="", flush=True)
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(base + "/api/health", timeout=5) as r:
                if r.status == 200:
                    print(" ready.")
                    return
        except (urllib.error.URLError, ConnectionError, OSError):
            pass
        print(".", end="", flush=True)
        time.sleep(3)
    print()
    sys.exit("Backend not reachable. Check it with: docker compose logs --tail 30 backend")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://localhost:8000")
    p.add_argument("--admin", default="admin")
    p.add_argument("--password", default="Admin@12345", help="current admin password")
    p.add_argument("--new-admin-password", help="replacement if the admin must change its password")
    p.add_argument("--voters-must-change", action="store_true", help="force voters to change their password")
    a = p.parse_args()
    wait_until_ready(a.url.rstrip("/"))

    code, data = call(a.url, "/api/auth/login", "POST", {"username": a.admin, "password": a.password})
    if code != 200:
        sys.exit(f"Admin sign-in failed ({code}): {data}. If you already changed the admin password, "
                 "pass it with --password")
    tok = data["access_token"]

    if data.get("must_change_password"):
        print("The admin account still uses its initial password and must change it.")
        while True:
            new = a.new_admin_password or getpass.getpass(
                "New admin password (10+ characters, 3 of: lowercase, uppercase, digits, symbols): ")
            code, res = call(a.url, "/api/auth/change-password", "POST",
                             {"current_password": a.password, "new_password": new}, tok)
            if code == 200:
                tok = res["access_token"]
                print("Admin password changed. Use the new password to sign in from now on.")
                break
            print(f"Refused: {res.get('detail') if isinstance(res, dict) else res}")
            if a.new_admin_password:
                sys.exit(1)

    for name in ("Alice Martin", "Bilal Haddad", "Chloé Dubois"):
        print("candidate", name, call(a.url, "/api/admin/candidates", "POST", {"name": name}, tok)[0])
    for i in range(1, 6):
        body = {"username": f"voter{i}", "password": "Password@123", "full_name": f"Électeur {i}", "role": "voter",
                "must_change_password": a.voters_must_change}
        print("user", body["username"], call(a.url, "/api/admin/users", "POST", body, tok)[0])
    print("open", call(a.url, "/api/admin/election/open", "POST", token=tok))


if __name__ == "__main__":
    main()
