"""Tests for the rules of the line."""

import threading

import pytest

from line import Line, LineError


@pytest.fixture
def line(tmp_path):
    return Line(tmp_path / "test.db")


def join(line, count):
    return [line.join() for _ in range(count)]


def order(line):
    return [p["number"] for p in line.staff_view()["waiting"]]


def called_id(line, number):
    return next(p["id"] for p in line.staff_view()["called"] if p["number"] == number)


def serve_next(line):
    number = line.call("Room 1")
    line.done(called_id(line, number))


def texts_to(line, number):
    return [m["body"] for m in line.staff_view()["messages"] if m["number"] == number]


def test_people_are_served_in_the_order_they_joined(line):
    tokens = join(line, 3)
    assert [line.patient_view(t)["ahead"] for t in tokens] == [0, 1, 2]
    assert line.call("Room 1") == 1
    assert [line.patient_view(t)["ahead"] for t in tokens[1:]] == [0, 1]


def test_called_patient_sees_the_room(line):
    token, = join(line, 1)
    line.call("Room 3")
    view = line.patient_view(token)
    assert (view["status"], view["room"]) == ("called", "Room 3")
    assert texts_to(line, 1) == ["It's your turn. Go to Room 3."]


def test_stepping_out_keeps_your_place(line):
    tokens = join(line, 7)
    line.step_out(tokens[6])
    assert order(line) == [1, 2, 3, 4, 5, 6, 7]
    assert line.patient_view(tokens[6])["away"] == "out"


def test_head_back_alert_comes_once_at_three_ahead(line):
    tokens = join(line, 7)
    line.step_out(tokens[6])
    serve_next(line)
    serve_next(line)
    assert texts_to(line, 7) == [] and not line.patient_view(tokens[6])["head_back"]
    serve_next(line)
    assert line.patient_view(tokens[6])["ahead"] == 3
    assert line.patient_view(tokens[6])["head_back"]
    serve_next(line)
    assert texts_to(line, 7) == ["3 people ahead of you. Head back to the clinic now."]


def test_no_head_back_alert_for_people_who_stayed(line):
    join(line, 4)
    serve_next(line)
    assert texts_to(line, 4) == []


def test_near_the_front_you_only_get_a_short_break(line):
    tokens = join(line, 3)
    line.step_out(tokens[2])
    assert line.patient_view(tokens[2])["away"] == "break"
    assert not line.patient_view(tokens[2])["head_back"]
    serve_next(line)
    serve_next(line)
    assert line.patient_view(tokens[2])["head_back"]
    assert texts_to(line, 3) == ["You're next. Come back to the waiting room now."]


def test_missing_a_call_moves_you_down_three_not_out(line):
    tokens = join(line, 6)
    line.call("Room 1")
    line.did_not_come(called_id(line, 1))
    assert order(line) == [2, 3, 4, 1, 5, 6]
    view = line.patient_view(tokens[0])
    assert (view["status"], view["ahead"], view["missed"]) == ("waiting", 3, 1)


def test_missing_a_call_in_a_short_line(line):
    join(line, 2)
    line.call("Room 1")
    line.did_not_come(called_id(line, 1))
    assert order(line) == [2, 1]


def test_new_people_still_join_at_the_end_after_a_missed_call(line):
    join(line, 5)
    line.call("Room 1")
    line.did_not_come(called_id(line, 1))
    line.join()
    assert order(line) == [2, 3, 4, 1, 5, 6]


def test_one_person_per_room(line):
    join(line, 2)
    line.call("Room 1")
    with pytest.raises(LineError, match="Room 1 still has number 1"):
        line.call("Room 1")
    assert line.call("Room 2") == 2


def test_calling_an_empty_line_or_unknown_room(line):
    with pytest.raises(LineError, match="Nobody is waiting"):
        line.call("Room 1")
    line.join()
    with pytest.raises(LineError, match="Choose a room"):
        line.call("The roof")


def test_leaving_moves_everyone_up(line):
    tokens = join(line, 3)
    line.leave(tokens[0])
    assert line.patient_view(tokens[2])["ahead"] == 1
    assert line.patient_view(tokens[0])["status"] == "left"


def test_put_back_undoes_a_mistaken_done(line):
    join(line, 3)
    line.call("Room 1")
    ticket = called_id(line, 1)
    line.done(ticket)
    line.put_back(ticket)
    assert order(line) == [1, 2, 3]


def test_no_text_for_someone_without_a_phone(line):
    line.join(has_phone=False)
    line.call("Room 1")
    assert line.staff_view()["messages"] == []


def test_done_twice_is_harmless(line):
    join(line, 1)
    line.call("Room 1")
    ticket = called_id(line, 1)
    line.done(ticket)
    with pytest.raises(LineError):
        line.done(ticket)


def test_two_staff_calling_at_once_get_different_people(line):
    join(line, 4)
    results = []
    threads = [
        threading.Thread(target=lambda room=room: results.append(line.call(room)))
        for room in line.rooms
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [1, 2, 3, 4]
