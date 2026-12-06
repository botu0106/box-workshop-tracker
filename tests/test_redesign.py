"""Tests for the pages added in the redesign: overview, profile, settings, language, users."""
import re
from pathlib import Path

from tests.conftest import TEST_PASSWORD, TEST_USER
from tests.test_flow import _create_order, _finish, _stage_id, _start

ROOT = Path(__file__).resolve().parent.parent


# ---------- Overview ----------

def test_overview_shows_running_machine_and_recent_activity(client, db_cursor):
    order = _create_order(client, db_cursor, code="RUN-1")
    _start(client, order["order_id"], _stage_id(db_cursor, "CORRUGATE"))
    html = client.get("/home").get_data(as_text=True)
    assert "Hozir stanoklarda" in html
    assert "Gofroagregat" in html and "№ RUN-1" in html     # the machine and what it works on
    assert "data-since=" in html                             # running timer
    assert "Gofrokarton kesish boshlandi" in html            # activity feed


def test_logging_in_goes_to_the_overview_and_records_last_login(anon_client, db_cursor):
    response = anon_client.post("/login", data={"username": TEST_USER, "password": TEST_PASSWORD})
    assert response.headers["Location"].endswith("/home")
    db_cursor.execute("SELECT last_login_at FROM users WHERE username = %s;", (TEST_USER,))
    assert db_cursor.fetchone()["last_login_at"] is not None


# ---------- Profile ----------

def test_profile_counts_my_records(client, db_cursor):
    order = _create_order(client, db_cursor, code="MINE")
    stage_id = _stage_id(db_cursor, "CORRUGATE")
    _start(client, order["order_id"], stage_id)
    _finish(client, order["order_id"], stage_id)
    html = client.get("/profile").get_data(as_text=True)
    assert "Mening hissam" in html
    assert re.search(r"Kiritilgan buyurtmalar</span><b>1</b>", html)
    assert re.search(r"Yozilgan bosqichlar</span><b>1</b>", html)
    assert "№ MINE" in html


def test_password_change_checks_current_password_and_works(client, anon_client):
    wrong = client.post("/profile/password", data={
        "current_password": "nope", "new_password": "new-password-1", "new_password_confirm": "new-password-1",
    })
    assert wrong.status_code == 422 and "Hozirgi parol notoʻgʻri" in wrong.get_data(as_text=True)

    short = client.post("/profile/password", data={
        "current_password": TEST_PASSWORD, "new_password": "short", "new_password_confirm": "short",
    })
    assert short.status_code == 422 and "kamida 8 ta" in short.get_data(as_text=True)

    ok = client.post("/profile/password", data={
        "current_password": TEST_PASSWORD, "new_password": "new-password-1", "new_password_confirm": "new-password-1",
    })
    assert ok.status_code == 302
    old = anon_client.post("/login", data={"username": TEST_USER, "password": TEST_PASSWORD})
    assert "notoʻgʻri" in old.get_data(as_text=True)
    new = anon_client.post("/login", data={"username": TEST_USER, "password": "new-password-1"})
    assert new.status_code == 302


# ---------- Settings and language ----------

def test_settings_are_saved_and_used(client, db_cursor):
    client.post("/settings", data={"theme": "dark", "menu_collapsed": "on"},
                headers={"X-Requested-With": "fetch"})
    html = client.get("/home").get_data(as_text=True)
    assert 'data-theme="dark"' in html and "menu-collapsed" in html

    client.post("/settings", data={"theme": "purple", "language": "fr"})  # unknown values are ignored
    db_cursor.execute("SELECT theme, language FROM users WHERE username = %s;", (TEST_USER,))
    assert dict(db_cursor.fetchone()) == {"theme": "dark", "language": "uz"}


def test_english_interface(client):
    client.post("/settings", data={"language": "en"})
    html = client.get("/home").get_data(as_text=True)
    assert '<html lang="en"' in html
    assert "Overview" in html and "Orders" in html and "Bosh sahifa" not in html
    report = client.get("/dashboard").get_data(as_text=True)
    assert "Report" in report and "Production volume" in report


def test_visitors_can_switch_language(anon_client):
    anon_client.get("/lang/en")
    assert "Sign in" in anon_client.get("/login").get_data(as_text=True)
    anon_client.get("/lang/xx")  # unknown language: nothing changes
    assert "Sign in" in anon_client.get("/").get_data(as_text=True)


def test_every_text_has_an_english_translation():
    from app.i18n import EN
    keys = set()
    for path in (ROOT / "app" / "templates").glob("*.html"):
        keys |= set(re.findall(r"_\('((?:[^'\\]|\\.)*)'", path.read_text(encoding="utf-8")))
    for path in (ROOT / "app").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        keys |= set(re.findall(r'\bt\(\s*"((?:[^"\\]|\\.)*)"', text))
    reference = (ROOT / "db" / "reference_data.sql").read_text(encoding="utf-8")
    for block in re.findall(r"INSERT INTO (?:stages|box_types|machines) \([^)]*\) VALUES(.*?);", reference, re.S):
        keys |= {name for _, name in re.findall(r"\('([^']*)',\s*'([^']*)'\)", block)}
    missing = sorted(k for k in keys if k not in EN)
    assert not missing, missing


# ---------- Users ----------

def test_users_page_groups_and_unblocks(owner_client, anon_client, client, db_cursor):
    anon_client.post("/register", data={
        "username": "newbie", "password": "long-password", "password_confirm": "long-password",
    })
    html = owner_client.get("/users").get_data(as_text=True)
    assert "Tasdiq kutmoqda" in html and "newbie" in html

    db_cursor.execute("SELECT user_id FROM users WHERE username = %s;", (TEST_USER,))
    manager_id = db_cursor.fetchone()["user_id"]
    db_cursor.connection.commit()
    owner_client.post(f"/users/{manager_id}", data={"action": "block"})
    html = owner_client.get("/users").get_data(as_text=True)
    assert "Bloklangan" in html and "Faollashtirish" in html   # had logged in before, so it is blocked, not pending

    owner_client.post(f"/users/{manager_id}", data={"action": "unblock"})
    db_cursor.execute("SELECT active FROM users WHERE user_id = %s;", (manager_id,))
    assert db_cursor.fetchone()["active"] is True


def test_estimate_endpoint_for_the_order_form(client, db_cursor):
    assert client.get("/dashboard/estimate?box_code=NOPE&quantity=1").status_code == 422
    result = client.get("/dashboard/estimate?box_code=PLAIN&quantity=1000&material=yes").get_json()
    assert result["status"] == "no_data"   # no completed orders yet
