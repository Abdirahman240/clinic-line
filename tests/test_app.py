"""Tests for the web pages and who is allowed to do what."""

import pytest

from app import create_app


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path / "test.db", staff_pin="123456", public_url="http://clinic.test")


@pytest.fixture
def staff(app):
    client = app.test_client()
    client.post("/staff/sign-in", data={"pin": "123456"})
    return client


def join(client):
    return client.post("/join").headers["Location"].rsplit("/", 1)[1]


def test_joining_gives_a_private_page(app):
    phone = app.test_client()
    token = join(phone)
    assert phone.get(f"/t/{token}").status_code == 200
    assert phone.get(f"/api/t/{token}").json["number"] == 1


def test_scanning_twice_keeps_the_same_number(app):
    phone = app.test_client()
    assert join(phone) == join(phone)
    assert phone.get("/").status_code == 302


def test_staff_screen_needs_the_pin(app):
    stranger = app.test_client()
    assert stranger.get("/staff").status_code == 302
    assert stranger.get("/api/staff").status_code == 401
    assert stranger.post("/api/staff/reset").status_code == 401
    assert stranger.post("/staff/sign-in", data={"pin": "000000"}).status_code == 403


def test_pin_guessing_is_slowed_down(app):
    stranger = app.test_client()
    for _ in range(8):
        stranger.post("/staff/sign-in", data={"pin": "0"})
    assert stranger.post("/staff/sign-in", data={"pin": "123456"}).status_code == 429


def test_a_call_from_staff_reaches_the_phone(app, staff):
    phone = app.test_client()
    token = join(phone)
    reply = staff.post("/api/staff/call", json={"room": "Room 2"}).json
    assert reply["notice"] == "Called number 1 to Room 2."
    assert phone.get(f"/api/t/{token}").json["room"] == "Room 2"
    phone.post(f"/api/t/{token}/coming")
    assert staff.get("/api/staff").json["called"][0]["coming"] is True


def test_patients_never_see_anyone_else(app):
    join(app.test_client())
    phone = app.test_client()
    view = phone.get(f"/api/t/{join(phone)}").json
    assert set(view) == {
        "number", "status", "ahead", "away", "head_back", "room", "coming", "missed"}


def test_staff_problem_is_explained(staff):
    assert staff.post("/api/staff/call", json={"room": "Room 1"}).json["problem"] == "Nobody is waiting."


def test_old_link_after_reset(app, staff):
    phone = app.test_client()
    token = join(phone)
    staff.post("/api/staff/reset")
    assert phone.get(f"/t/{token}").status_code == 404
    assert phone.get(f"/api/t/{token}").status_code == 404
    assert phone.get("/").status_code == 200


def test_sign_shows_the_code(app):
    page = app.test_client().get("/sign").get_data(as_text=True)
    assert "<svg" in page and "http://clinic.test" in page
