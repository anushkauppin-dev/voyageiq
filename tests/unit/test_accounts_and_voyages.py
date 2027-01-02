"""Accounts, authorization, saved voyages, monitoring and the database schema (temporary SQLite)."""
import logging
import threading
from datetime import timedelta

import jwt
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import event, select, update
from sqlalchemy.exc import IntegrityError, OperationalError

from app import create_admin as admin_command
from app.api import auth
from app.core import security
from app.core.config import settings
from app.db import session as database
from app.db.models import Base, Ship, User, Voyage, VoyageCheck, utcnow
from app.main import app
from app.services import monitoring
from app.services.route_signature import sign_route

client = TestClient(app, raise_server_exceptions=False)
PASSWORD = "correct horse battery"
COORDS = [[13.05, 55.27], [12.1, 54.15]]


@pytest.fixture(autouse=True, scope="module")
def schema():
    database.migrate()


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(auth, "login_throttle", auth.LoginThrottle())
    yield
    with database.new_session() as db:
        for table in reversed(Base.metadata.sorted_tables):
            db.execute(table.delete())
        db.commit()


def login(email, password=PASSWORD):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def account():
    def create(email="a@example.org", role="user"):
        assert client.post("/auth/register", json={"email": email, "password": PASSWORD}).status_code == 201
        if role == "admin":
            admin_command.create_admin(email)
        return login(email)
    return create


def add_ship(headers, **kw):
    r = client.post("/ships", headers=headers, json={"name": "Aurora", "vessel_type": "container", "power_kw": 10000,
                                                     "vessel_max_speed_knots": 20, **kw})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def voyage_body(ship_id, **kw):
    return {"name": "Trip", "ship_id": ship_id, "speed_knots": 15, "departure_time": utcnow().isoformat(),
            "route": {"voyage_id": "VQ-1", "coordinates": COORDS, "total_distance_km": 139.0,
                      "route_signature": sign_route("VQ-1", COORDS, 139.0)}, **kw}


def add_voyage(headers, ship_id, active=False, **kw):
    r = client.post("/voyages", headers=headers, json=voyage_body(ship_id, **kw))
    assert r.status_code == 201, r.text
    if active:
        assert client.patch(f"/voyages/{r.json()['id']}", headers=headers, json={"status": "active"}).status_code == 200
    return r.json()["id"]


# ------------------------------------------------------------ passwords and tokens

def test_passwords_are_salted_and_verified():
    a, b = security.hash_password("pässword"), security.hash_password("pässword")
    assert a != b and "pässword" not in a
    assert security.verify_password("pässword", a) and not security.verify_password("password", a)
    assert security.verify_password("anything", None) is False


def token(**changes):
    now = utcnow()
    claims = {"iss": "voyageiq", "sub": "1", "ver": 0, "iat": now, "exp": now + timedelta(minutes=5), **changes}
    return {k: v for k, v in claims.items() if v is not None}


@pytest.mark.parametrize("bad", [
    lambda: jwt.encode(token(exp=utcnow() - timedelta(seconds=1)), security._secret, "HS256"),
    lambda: jwt.encode(token(), "another-secret-that-is-long-enough-123", "HS256"),
    lambda: jwt.encode(token(), None, "none"),
    lambda: jwt.encode(token(), security._secret, "HS384"),
    lambda: jwt.encode(token(iss="other"), security._secret, "HS256"),
    lambda: jwt.encode(token(exp=None), security._secret, "HS256"),
    lambda: jwt.encode(token(ver=None), security._secret, "HS256"),
    lambda: jwt.encode(token(sub="x"), security._secret, "HS256"),
    lambda: jwt.encode(token(sub="999999"), security._secret, "HS256"),
    lambda: "garbage", lambda: "",
], ids=["expired", "forged", "alg-none", "other-alg", "issuer", "no-expiry", "no-version", "bad-subject",
        "unknown-user", "garbage", "empty"])
def test_invalid_tokens_are_401(bad):
    r = client.get("/auth/me", headers={"Authorization": f"Bearer {bad()}"})
    assert r.status_code == 401 and r.headers["WWW-Authenticate"] == "Bearer"


PROTECTED = [("GET", "/auth/me"), ("POST", "/auth/logout"), ("POST", "/auth/password"), ("GET", "/users"),
             ("PATCH", "/users/1"), ("POST", "/ships"), ("GET", "/ships"), ("GET", "/ships/1"), ("PUT", "/ships/1"),
             ("DELETE", "/ships/1"), ("POST", "/voyages"), ("GET", "/voyages"), ("GET", "/voyages/1"),
             ("PATCH", "/voyages/1"), ("GET", "/voyages/1/checks")]


@pytest.mark.parametrize("prefix", ["", "/api"])
def test_every_account_endpoint_needs_a_login(prefix):
    for method, path in PROTECTED:
        assert client.request(method, prefix + path, json={}).status_code == 401, (method, path)


def test_protected_list_is_complete():
    public = {"/auth/register", "/auth/login"}
    paths = app.openapi()["paths"]
    found = {(m.upper(), p) for p, ops in paths.items() for m in ops
             if p.split("/")[1] in ("auth", "users", "ships", "voyages") and p not in public}
    assert found == {(m, {"/users/1": "/users/{user_id}", "/ships/1": "/ships/{ship_id}",
                          "/voyages/1": "/voyages/{voyage_id}",
                          "/voyages/1/checks": "/voyages/{voyage_id}/checks"}.get(p, p)) for m, p in PROTECTED}


# ------------------------------------------------------------ accounts

def test_register_login_me(account):
    headers = account("User@Example.org")
    me = client.get("/auth/me", headers=headers).json()
    assert me["email"] == "user@example.org" and me["role"] == "user" and "password" not in str(me)
    r = client.post("/auth/register", json={"email": "USER@example.org", "password": PASSWORD})
    assert r.status_code == 409


@pytest.mark.parametrize("body", [{"email": "no-at", "password": PASSWORD}, {"email": "a@b.c", "password": "short"},
                                  {"email": "a@b.c", "password": "x" * 129}])
def test_invalid_registration(body):
    assert client.post("/auth/register", json=body).status_code == 422


def test_nobody_can_register_as_admin():
    r = client.post("/auth/register", json={"email": "x@example.org", "password": PASSWORD, "role": "admin"})
    assert r.json()["role"] == "user"


def test_registration_can_be_closed(monkeypatch):
    monkeypatch.setattr(settings, "allow_registration", False)
    assert client.post("/auth/register", json={"email": "x@example.org", "password": PASSWORD}).status_code == 403


def test_wrong_password_and_unknown_user_look_the_same(account):
    account()
    answers = [client.post("/auth/login", json={"email": e, "password": "wrong"}) for e in ("a@example.org", "no@example.org")]
    assert [a.status_code for a in answers] == [401, 401] and answers[0].json() == answers[1].json()


def test_password_guessing_is_slowed_down(account):
    account()
    for _ in range(auth.LoginThrottle.MAX_FAILURES):
        client.post("/auth/login", json={"email": "a@example.org", "password": "wrong"})
    r = client.post("/auth/login", json={"email": "a@example.org", "password": PASSWORD})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0


def test_logout_password_change_and_deactivation_end_sessions(account):
    headers = account()
    assert client.post("/auth/logout", headers=headers).status_code == 204
    assert client.get("/auth/me", headers=headers).status_code == 401
    headers, new = login("a@example.org"), "another long password"
    assert client.post("/auth/password", headers=headers, json={"current_password": "x", "new_password": new}).status_code == 400
    assert client.post("/auth/password", headers=headers, json={"current_password": PASSWORD, "new_password": new}).status_code == 204
    assert client.get("/auth/me", headers=headers).status_code == 401
    headers, admin = login("a@example.org", new), account("admin@example.org", "admin")
    user_id = client.get("/auth/me", headers=headers).json()["id"]
    assert client.patch(f"/users/{user_id}", headers=admin, json={"is_active": False}).json()["is_active"] is False
    assert client.get("/auth/me", headers=headers).status_code == 401
    assert client.post("/auth/login", json={"email": "a@example.org", "password": new}).status_code == 401


def test_user_administration_needs_the_admin_role(account):
    user, admin = account(), account("admin@example.org", "admin")
    assert client.get("/users", headers=user).status_code == 403
    assert client.patch("/users/1", headers=user, json={"role": "admin"}).status_code == 403
    assert len(client.get("/users", headers=admin).json()) == 2
    own_id = client.get("/auth/me", headers=admin).json()["id"]
    assert client.patch(f"/users/{own_id}", headers=admin, json={"role": "user"}).status_code == 409
    assert client.patch("/users/999999", headers=admin, json={"role": "user"}).status_code == 404


def test_admin_command(account):
    assert "Created" in admin_command.create_admin("new@example.org", lambda _: PASSWORD)
    assert client.get("/users", headers=login("new@example.org")).status_code == 200
    with pytest.raises(ValueError):
        admin_command.create_admin("weak@example.org", lambda _: "short")


# ------------------------------------------------------------ ships and voyages

def test_other_users_ships_and_voyages_are_invisible(account):
    owner, other, admin = account(), account("b@example.org"), account("admin@example.org", "admin")
    ship = add_ship(owner)
    voyage = add_voyage(owner, ship)
    ship_body = {"name": "X", "vessel_type": "container"}
    attempts = [("GET", f"/ships/{ship}", None), ("PUT", f"/ships/{ship}", ship_body), ("DELETE", f"/ships/{ship}", None),
                ("GET", f"/voyages/{voyage}", None), ("PATCH", f"/voyages/{voyage}", {"status": "active"}),
                ("GET", f"/voyages/{voyage}/checks", None), ("POST", "/voyages", voyage_body(ship))]
    for method, path, body in attempts:
        assert client.request(method, path, headers=other, json=body).status_code == 404, (method, path)
        expected = 200 if method == "GET" else 404              # administrators read, but do not change
        assert client.request(method, path, headers=admin, json=body).status_code == expected, (method, path)
    assert client.get("/ships", headers=other).json() == client.get("/voyages", headers=other).json() == []
    assert client.get(f"/ships/{ship}", headers=owner).json()["name"] == "Aurora"


def test_ship_lifecycle(account):
    headers = account()
    ship = add_ship(headers)
    assert client.post("/ships", headers=headers, json={"name": "X", "vessel_type": "submarine"}).status_code == 422
    r = client.put(f"/ships/{ship}", headers=headers, json={"name": "Borealis", "vessel_type": " RO_RO ", "max_wave_height_m": 3})
    assert (r.json()["name"], r.json()["vessel_type"], r.json()["power_kw"]) == ("Borealis", "ro_ro", None)
    voyage_ship = add_ship(headers)
    add_voyage(headers, voyage_ship)
    assert client.delete(f"/ships/{ship}", headers=headers).status_code == 204
    assert client.delete(f"/ships/{voyage_ship}", headers=headers).status_code == 409


def test_voyage_stores_the_planned_route_with_eta_and_fuel(account):
    headers = account()
    v = client.get(f"/voyages/{add_voyage(headers, add_ship(headers))}", headers=headers).json()
    assert v["coordinates"] == COORDS and v["ship"]["name"] == "Aurora" and v["status"] == "planned"
    assert v["eta_hours"] == round(139.0 / (15 * 1.852), 2) and v["fuel_consumption_tonnes"] > 0
    assert v["risk_level"] == "unknown" and v["departure_time"].endswith(("Z", "+00:00"))


def test_unsigned_or_changed_routes_are_refused(account):
    headers = account()
    body = voyage_body(add_ship(headers))
    body["route"]["total_distance_km"] = 100.0
    assert client.post("/voyages", headers=headers, json=body).status_code == 409


def test_status_changes(account):
    headers = account()
    voyage = add_voyage(headers, add_ship(headers))

    def change(status):
        return client.patch(f"/voyages/{voyage}", headers=headers, json={"status": status})
    assert change("completed").status_code == 409
    assert change("active").json()["next_check_at"]
    assert change("active").status_code == 409
    assert change("completed").json()["next_check_at"] is None
    assert change("cancelled").status_code == 409


def test_listing_pages_without_extra_queries_or_coordinates(account):
    headers = account()
    ids = [add_voyage(headers, add_ship(headers)) for _ in range(5)]
    queries = []
    event.listen(database.get_engine(), "before_cursor_execute", lambda *a: queries.append(a[2]))
    first = client.get("/voyages?limit=3", headers=headers).json()
    assert len(queries) == 2, queries                             # the user, then voyages with their ships
    assert "coordinates" not in queries[1]
    assert [v["id"] for v in first] == ids[:1:-1]
    rest = client.get(f"/voyages?limit=3&before_id={first[-1]['id']}", headers=headers).json()
    assert [v["id"] for v in rest] == ids[1::-1]
    assert client.get("/voyages?status=active", headers=headers).json() == []
    assert client.get("/voyages?limit=1000", headers=headers).status_code == 422


# ------------------------------------------------------------ monitoring

def risk(level="low", complete=True):
    return {"level": level, "complete": complete}


@pytest.fixture
def weather(monkeypatch):
    """weather(outcome, ...): results of successive lookups (the last repeats)."""
    calls = []

    def install(*outcomes):
        calls.clear()

        def fake(coordinates, distance, ship_limits=None):
            calls.append({"coordinates": coordinates, "ship_limits": ship_limits})
            outcome = outcomes[min(len(calls), len(outcomes)) - 1]
            if isinstance(outcome, Exception):
                raise outcome
            return {"route_risk": outcome, "weather_status": "complete" if outcome["level"] != "unknown" else "unavailable"}
        monkeypatch.setattr(monitoring, "analyze_route_environment", fake)
        monkeypatch.setattr(monitoring, "PAUSE_BETWEEN_VOYAGES_S", 0)
        return calls
    return install


@pytest.fixture
def monitor():
    return monitoring.VoyageMonitor(timedelta(hours=1))


def make_due(voyage_id):
    with database.new_session() as db:
        db.execute(update(Voyage).where(Voyage.id == voyage_id).values(next_check_at=utcnow() - timedelta(seconds=1)))
        db.commit()


def test_only_active_due_voyages_are_checked_once(account, weather, monitor):
    headers = account()
    ship = add_ship(headers, max_wave_height_m=3)
    add_voyage(headers, ship)                                     # planned: not monitored
    active = add_voyage(headers, ship, active=True)
    calls = weather(risk())
    assert monitor.run_once() == 1 and monitor.run_once() == 0
    assert calls == [{"coordinates": [tuple(c) for c in COORDS],
                      "ship_limits": {"max_wave_height_m": 3, "max_wind_speed_ms": None}}]
    v = client.get(f"/voyages/{active}", headers=headers).json()
    assert v["risk_level"] == "low" and v["last_checked_at"] and v["next_check_at"] > v["last_checked_at"]


def test_alert_only_when_the_risk_rises(account, weather, monitor):
    headers = account()
    voyage = add_voyage(headers, add_ship(headers), active=True)
    weather(risk("moderate"), risk("high"), risk("high"), risk("low", complete=False), risk("severe"), risk("low"))
    levels = []
    for _ in range(6):
        make_due(voyage)
        assert monitor.run_once() == 1
        levels.append(client.get(f"/voyages/{voyage}", headers=headers).json()["risk_level"])
    # Incomplete data does not lower the level.
    assert levels == ["moderate", "high", "high", "high", "severe", "low"]
    checks = client.get(f"/voyages/{voyage}/checks", headers=headers).json()
    assert [c["alert"] for c in reversed(checks)] == [False, True, False, False, True, False]
    assert len(client.get(f"/voyages/{voyage}/checks?alerts_only=true", headers=headers).json()) == 2


@pytest.mark.parametrize("failure", [RuntimeError("boom"), risk("unknown", False)], ids=["exception", "no-weather"])
def test_failed_check_is_recorded_retried_soon_and_does_not_stop_others(account, weather, monitor, failure):
    headers = account()
    ship = add_ship(headers)
    first, second = (add_voyage(headers, ship, active=True) for _ in range(2))
    weather(failure, risk("moderate"))
    assert monitor.run_once() == 2
    checks = [client.get(f"/voyages/{v}/checks", headers=headers).json()[0] for v in (first, second)]
    assert [c["succeeded"] for c in checks] == [False, True] and checks[0]["risk_level"] == "unknown"
    with database.new_session() as db:
        retry, regular = (db.get(Voyage, v).next_check_at - utcnow() for v in (first, second))
    assert retry < timedelta(minutes=16) < timedelta(minutes=55) < regular
    assert monitor.metrics()["failures"] == 1


def test_parallel_workers_do_not_check_a_voyage_twice(account, weather):
    headers = account()
    ship = add_ship(headers)
    voyages = [add_voyage(headers, ship, active=True) for _ in range(4)]
    calls = weather(risk())
    workers = [monitoring.VoyageMonitor(timedelta(hours=1)) for _ in range(4)]       # as in 4 processes
    threads = [threading.Thread(target=w.run_once) for w in workers]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(calls) == len(voyages) and sum(w.metrics()["failures"] for w in workers) == 0
    with database.new_session() as db:
        assert sorted(db.scalars(select(VoyageCheck.voyage_id))) == voyages


def test_runs_in_one_process_do_not_overlap(monitor):
    with monitor._run_lock:
        assert monitor.run_once() == 0


def test_voyage_cancelled_during_its_check_is_not_rescheduled(account, weather, monitor, monkeypatch):
    headers = account()
    voyage = add_voyage(headers, add_ship(headers), active=True)

    def cancel_meanwhile(*args, **kwargs):
        assert client.patch(f"/voyages/{voyage}", headers=headers, json={"status": "cancelled"}).status_code == 200
        raise RuntimeError("weather failed too")
    monkeypatch.setattr(monitoring, "analyze_route_environment", cancel_meanwhile)
    monitor.run_once()
    v = client.get(f"/voyages/{voyage}", headers=headers).json()
    assert v["status"] == "cancelled" and v["next_check_at"] is None


def test_forgotten_voyages_are_not_checked_for_ever(account, weather, monitor):
    headers = account()
    voyage = add_voyage(headers, add_ship(headers), active=True, departure_time="2020-01-01T00:00:00Z")
    calls = weather(risk())
    assert monitor.run_once() == 0 and not calls
    assert client.get(f"/voyages/{voyage}", headers=headers).json()["next_check_at"] is None


def test_background_thread_survives_errors_and_stops(monkeypatch):
    monkeypatch.setattr(monitoring, "POLL_S", 0.01)
    m, runs, enough = monitoring.VoyageMonitor(timedelta(hours=1)), [], threading.Event()

    def run():
        runs.append(1)
        if len(runs) >= 3:
            enough.set()
        raise OperationalError("x", {}, Exception())
    monkeypatch.setattr(m, "run_once", run)
    m.start()
    m.start()                                                     # a second start changes nothing
    assert enough.wait(5) and m.metrics()["running"]
    m.stop()
    assert not m.metrics()["running"]
    off = monitoring.VoyageMonitor(timedelta(0))
    off.start()
    assert not off.metrics()["running"]


# ------------------------------------------------------------ database

def test_migrations_match_the_models():
    with database.get_engine().connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        assert compare_metadata(context, Base.metadata) == []


def test_database_rejects_inconsistent_rows():
    for row in (Ship(owner_id=999, name="x", vessel_type="container"), User(email="r@x.y", password_hash="x", role="root")):
        with database.new_session() as db, pytest.raises(IntegrityError):
            db.add(row)
            db.commit()


def test_database_failure_is_503_without_details_and_routing_still_works(monkeypatch, caplog):
    def broken():
        raise OperationalError("SELECT secret@example.org", {}, Exception("password=hunter2"))
    monkeypatch.setattr(auth, "select", lambda *_: broken())
    with caplog.at_level(logging.INFO):
        r = client.post("/auth/login", json={"email": "a@example.org", "password": "x"})
    assert r.status_code == 503 and "secret" not in r.text + caplog.text and "hunter2" not in r.text + caplog.text
    assert client.get("/health/live").status_code == 200


def test_secrets_are_not_shown_in_settings():
    s = type(settings)(database_url="postgresql://u:hunter2@db/x", jwt_secret="s" * 40)
    assert "hunter2" not in repr(s) and "s" * 40 not in repr(s)
