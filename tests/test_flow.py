"""Tests for the route checklist: start and finish a stage, automatic order completion."""


def _create_order(client, cur, code="F-1", box_code="PLAIN", finishing="none", quantity="1000",
                  received_at="2026-10-20T09:00"):
    cur.execute("SELECT box_type_id FROM box_types WHERE code = %s;", (box_code,))
    box_type_id = cur.fetchone()["box_type_id"]
    client.post("/orders/new", data={
        "order_code": code,
        "box_type_id": str(box_type_id),
        "quantity": quantity,
        "received_at": received_at,
        "finishing": finishing,
    })
    cur.execute("SELECT * FROM orders WHERE order_code = %s;", (code,))
    return cur.fetchone()


def _stage_id(cur, code):
    cur.execute("SELECT stage_id FROM stages WHERE code = %s;", (code,))
    return cur.fetchone()["stage_id"]


def _start(client, order_id, stage_id, started_at="2026-10-21T09:00"):
    return client.post(
        f"/orders/{order_id}/stages/{stage_id}/start",
        data={"started_at": started_at},
        follow_redirects=True,
    )


def _finish(client, order_id, stage_id, finished_at="2026-10-21T10:00", **fields):
    data = {"boxes_completed": "1000", "boxes_defective": "0", "finished_at": finished_at}
    data.update(fields)
    return client.post(
        f"/orders/{order_id}/stages/{stage_id}/finish", data=data, follow_redirects=True,
    )


def test_start_and_finish_record_stage_with_provenance(client, db_cursor):
    order = _create_order(client, db_cursor)
    cutting = _stage_id(db_cursor, "CORRUGATE")

    _start(client, order["order_id"], cutting)
    _finish(client, order["order_id"], cutting, boxes_defective="5", operators="2")

    db_cursor.execute(
        """
        SELECT se.*, m.code AS machine_code
        FROM stage_events se LEFT JOIN machines m USING (machine_id)
        WHERE se.order_id = %s;
        """,
        (order["order_id"],),
    )
    stage = db_cursor.fetchone()
    assert stage["machine_code"] == "M01"          # filled in automatically
    assert stage["boxes_completed"] == 1000
    assert stage["boxes_defective"] == 5
    assert stage["operators"] == 2
    assert stage["entered_by"] == "manager"
    assert stage["entry_mode"] == "end_of_day"     # recorded long after it happened


def test_stage_cannot_be_started_twice(client, db_cursor):
    order = _create_order(client, db_cursor)
    cutting = _stage_id(db_cursor, "CORRUGATE")

    _start(client, order["order_id"], cutting)
    response = _start(client, order["order_id"], cutting)

    assert "allaqachon boshlangan" in response.get_data(as_text=True)
    db_cursor.execute("SELECT COUNT(*) AS n FROM stage_events WHERE order_id = %s;", (order["order_id"],))
    assert db_cursor.fetchone()["n"] == 1


def test_finish_rejects_more_boxes_than_ordered(client, db_cursor):
    order = _create_order(client, db_cursor)
    cutting = _stage_id(db_cursor, "CORRUGATE")
    _start(client, order["order_id"], cutting)

    response = _finish(client, order["order_id"], cutting, boxes_completed="1200")

    assert "koʻp boʻlishi mumkin emas" in response.get_data(as_text=True)
    db_cursor.execute("SELECT finished_at FROM stage_events WHERE order_id = %s;", (order["order_id"],))
    assert db_cursor.fetchone()["finished_at"] is None


def test_start_before_order_received_is_rejected(client, db_cursor):
    order = _create_order(client, db_cursor)
    response = _start(client, order["order_id"], _stage_id(db_cursor, "CORRUGATE"),
                      started_at="2026-10-19T09:00")

    assert "qabul qilinishidan oldin" in response.get_data(as_text=True)
    db_cursor.execute("SELECT COUNT(*) AS n FROM stage_events;")
    assert db_cursor.fetchone()["n"] == 0


def test_order_completes_automatically_after_last_stage(client, db_cursor):
    order = _create_order(client, db_cursor)
    route = ["CORRUGATE", "MOUNT", "DIECUT", "GLUING"]

    for hour, code in enumerate(route, start=9):
        stage_id = _stage_id(db_cursor, code)
        _start(client, order["order_id"], stage_id, started_at=f"2026-10-21T{hour:02d}:00")
        _finish(client, order["order_id"], stage_id, finished_at=f"2026-10-21T{hour:02d}:45")

    db_cursor.execute(
        """
        SELECT o.completed_by,
               o.completed_at = (SELECT MAX(finished_at) FROM stage_events
                                 WHERE order_id = o.order_id) AS at_last_finish
        FROM orders o WHERE o.order_id = %s;
        """,
        (order["order_id"],),
    )
    row = db_cursor.fetchone()
    assert row["at_last_finish"] is True
    assert row["completed_by"] == "manager"


def test_route_shows_only_the_chosen_finishing(client, db_cursor):
    order = _create_order(client, db_cursor, box_code="OFFSET", finishing="laminate")
    page = client.get(f"/orders/{order['order_id']}").get_data(as_text=True)

    assert "Laminatsiya" in page
    assert "Laklash" not in page


def test_plain_box_ignores_finishing_choice(client, db_cursor):
    order = _create_order(client, db_cursor, box_code="PLAIN", finishing="lacquer")
    assert order["finishing"] == "none"


def test_order_can_be_edited_and_edit_is_recorded(client, db_cursor):
    order = _create_order(client, db_cursor, code="BRAND NAME")
    client.post(f"/orders/{order['order_id']}/edit", data={
        "order_code": "118",
        "box_type_id": str(order["box_type_id"]),
        "quantity": "1500",
        "received_at": "2026-10-20T08:30",
    })
    db_cursor.execute("SELECT * FROM orders WHERE order_id = %s;", (order["order_id"],))
    row = db_cursor.fetchone()
    assert row["order_code"] == "118"
    assert row["quantity"] == 1500
    assert row["updated_by"] == "manager"
    assert row["entered_by"] == "manager"  # original provenance kept


def test_box_type_is_locked_after_a_stage_is_recorded(client, db_cursor):
    order = _create_order(client, db_cursor)
    _start(client, order["order_id"], _stage_id(db_cursor, "CORRUGATE"))
    db_cursor.execute("SELECT box_type_id FROM box_types WHERE code = 'MICRO';")
    micro = db_cursor.fetchone()["box_type_id"]

    client.post(f"/orders/{order['order_id']}/edit", data={
        "order_code": "F-1", "box_type_id": str(micro), "quantity": "1000",
        "received_at": "2026-10-20T09:00",
    })
    db_cursor.execute("SELECT box_type_id FROM orders WHERE order_id = %s;", (order["order_id"],))
    assert db_cursor.fetchone()["box_type_id"] == order["box_type_id"]


from app.validation import WORKSHOP_TZ  # noqa: E402


def _route_codes(client, order_id):
    """Stage codes shown for an order, read from the JSON API."""
    return [stage["code"] for stage in client.get(f"/api/v1/orders/{order_id}").get_json()["stages"]]


def test_glue_roller_and_press_are_one_step(client, db_cursor):
    order = _create_order(client, db_cursor, code="KP-1")
    mount = _stage_id(db_cursor, "MOUNT")
    page = client.get(f"/orders/{order['order_id']}").get_data(as_text=True)
    assert "Kleyval + press" in page

    _start(client, order["order_id"], mount, started_at="2026-10-21T09:00")
    _finish(client, order["order_id"], mount, finished_at="2026-10-21T10:30",
            boxes_defective="7", operators="3")
    db_cursor.execute(
        """
        SELECT s.code, se.started_at, se.finished_at, se.operators, se.boxes_defective
        FROM stage_events se JOIN stages s USING (stage_id)
        WHERE se.order_id = %s ORDER BY s.code;
        """,
        (order["order_id"],),
    )
    rows = {row["code"]: row for row in db_cursor.fetchall()}
    assert set(rows) == {"MOUNT", "PRESS"}
    assert rows["PRESS"]["started_at"] == rows["MOUNT"]["started_at"]
    assert rows["PRESS"]["finished_at"] == rows["MOUNT"]["finished_at"]
    assert rows["PRESS"]["operators"] == 3
    # defects are counted once, on the glue roller
    assert rows["MOUNT"]["boxes_defective"] == 7 and rows["PRESS"]["boxes_defective"] == 0


def test_deleting_the_merged_step_removes_the_press_too(client, db_cursor):
    order = _create_order(client, db_cursor, code="KP-2")
    mount = _stage_id(db_cursor, "MOUNT")
    _start(client, order["order_id"], mount)
    db_cursor.execute(
        "SELECT se.stage_event_id FROM stage_events se JOIN stages s USING (stage_id) "
        "WHERE se.order_id = %s AND s.code = 'MOUNT';", (order["order_id"],))
    event_id = db_cursor.fetchone()["stage_event_id"]
    db_cursor.connection.commit()
    client.post(f"/stages/{event_id}/delete")
    db_cursor.execute("SELECT COUNT(*) AS n FROM stage_events WHERE order_id = %s;", (order["order_id"],))
    assert db_cursor.fetchone()["n"] == 0


def test_correcting_the_merged_step_updates_the_press(client, db_cursor):
    order = _create_order(client, db_cursor, code="KP-3")
    mount = _stage_id(db_cursor, "MOUNT")
    _start(client, order["order_id"], mount, started_at="2026-10-21T09:00")
    _finish(client, order["order_id"], mount, finished_at="2026-10-21T10:00")
    db_cursor.execute(
        "SELECT se.stage_event_id, se.machine_id FROM stage_events se JOIN stages s USING (stage_id) "
        "WHERE se.order_id = %s AND s.code = 'MOUNT';", (order["order_id"],))
    event = db_cursor.fetchone()
    db_cursor.connection.commit()
    client.post(f"/stages/{event['stage_event_id']}/edit", data={
        "machine_id": str(event["machine_id"]), "started_at": "2026-10-21T09:30",
        "finished_at": "2026-10-21T11:00", "boxes_completed": "1000", "boxes_defective": "0",
        "operators": "3", "entry_mode": "realtime",
    })
    db_cursor.execute(
        "SELECT se.started_at, se.finished_at FROM stage_events se JOIN stages s USING (stage_id) "
        "WHERE se.order_id = %s AND s.code = 'PRESS';", (order["order_id"],))
    press = db_cursor.fetchone()
    assert press["started_at"].astimezone(WORKSHOP_TZ).strftime("%H:%M") == "09:30"
    assert press["finished_at"].astimezone(WORKSHOP_TZ).strftime("%H:%M") == "11:00"


def test_drying_starts_when_offset_printing_finishes(client, db_cursor):
    order = _create_order(client, db_cursor, code="DRY-1", box_code="OFFSET")
    offset = _stage_id(db_cursor, "OFFSET")
    _start(client, order["order_id"], offset, started_at="2026-10-21T09:00")
    _finish(client, order["order_id"], offset, finished_at="2026-10-21T13:00")
    db_cursor.execute(
        "SELECT se.started_at, se.finished_at FROM stage_events se JOIN stages s USING (stage_id) "
        "WHERE se.order_id = %s AND s.code = 'DRYING';", (order["order_id"],))
    drying = db_cursor.fetchone()
    assert drying["started_at"].astimezone(WORKSHOP_TZ).strftime("%d.%m %H:%M") == "21.10 13:00"
    assert drying["finished_at"] is None   # the manager marks when it is dry
    page = client.get(f"/orders/{order['order_id']}").get_data(as_text=True)
    assert "Quridi" in page
    drying_form = client.get(f"/orders/{order['order_id']}/stages/{_stage_id(db_cursor, 'DRYING')}/finish")
    html = drying_form.get_data(as_text=True)
    assert "Qachon tugadi?" in html            # the real time can still be entered later
    assert "Nechta kishi ishladi?" not in html  # nobody works while it dries


def test_routes_have_no_paper_cutting_and_micro_is_not_glued(client, db_cursor):
    offset = _create_order(client, db_cursor, code="R-1", box_code="OFFSET")
    micro = _create_order(client, db_cursor, code="R-2", box_code="MICRO", finishing="lacquer")
    assert _route_codes(client, offset["order_id"]) == [
        "OFFSET", "DRYING", "CORRUGATE", "MOUNT", "DIECUT", "GLUING"]
    assert _route_codes(client, micro["order_id"]) == ["OFFSET", "DRYING", "LACQUER", "DIECUT"]
    db_cursor.execute("SELECT COUNT(*) AS n FROM machines WHERE code = 'M02';")
    assert db_cursor.fetchone()["n"] == 0


def test_order_form_knows_each_box_type(client):
    page = client.get("/orders/new").get_data(as_text=True)
    assert 'data-code="PLAIN"' in page and 'data-code="OFFSET"' in page
    assert "&#34;PLAIN&#34;" not in page and "&quot;PLAIN&quot;" not in page
    assert "Xomashyo" not in page
    assert '"glue_codes": ["OFFSET", "PLAIN", "STENCIL"]' in page


GLUED_ROUTE = ["CORRUGATE", "MOUNT", "DIECUT", "GLUING"]


def test_unglued_order_skips_gluing_and_completes_after_diecut(client, db_cursor):
    db_cursor.execute("SELECT box_type_id FROM box_types WHERE code = 'PLAIN';")
    client.post("/orders/new", data={
        "order_code": "LOCK-1", "box_type_id": str(db_cursor.fetchone()["box_type_id"]),
        "quantity": "1000", "received_at": "2026-10-20T09:00",
        "glued": "no",
    })
    db_cursor.execute("SELECT * FROM orders WHERE order_code = 'LOCK-1';")
    order = db_cursor.fetchone()
    assert order["glued"] is False

    page = client.get(f"/orders/{order['order_id']}").get_data(as_text=True)
    assert "Yelimlash" not in page and "yelimsiz" in page

    for hour, code in enumerate(GLUED_ROUTE[:-1], start=9):
        stage_id = _stage_id(db_cursor, code)
        _start(client, order["order_id"], stage_id, started_at=f"2026-10-21T{hour:02d}:00")
        _finish(client, order["order_id"], stage_id, finished_at=f"2026-10-21T{hour:02d}:45")
    db_cursor.execute("SELECT completed_at FROM orders WHERE order_id = %s;", (order["order_id"],))
    assert db_cursor.fetchone()["completed_at"] is not None


def test_turning_gluing_off_later_completes_a_finished_order(client, db_cursor):
    order = _create_order(client, db_cursor, code="LOCK-2")
    for hour, code in enumerate(GLUED_ROUTE[:-1], start=9):
        stage_id = _stage_id(db_cursor, code)
        _start(client, order["order_id"], stage_id, started_at=f"2026-10-21T{hour:02d}:00")
        _finish(client, order["order_id"], stage_id, finished_at=f"2026-10-21T{hour:02d}:45")
    db_cursor.execute("SELECT completed_at FROM orders WHERE order_id = %s;", (order["order_id"],))
    assert db_cursor.fetchone()["completed_at"] is None   # gluing still missing
    db_cursor.connection.commit()

    client.post(f"/orders/{order['order_id']}/edit", data={
        "order_code": "LOCK-2", "box_type_id": str(order["box_type_id"]), "quantity": "1000",
        "received_at": "2026-10-20T09:00", "glued": "no",
    })
    db_cursor.execute("SELECT glued, completed_at FROM orders WHERE order_id = %s;", (order["order_id"],))
    row = db_cursor.fetchone()
    assert row["glued"] is False
    assert row["completed_at"] is not None


def test_urgent_order_can_have_many_operators(client, db_cursor):
    order = _create_order(client, db_cursor, code="RUSH")
    stage_id = _stage_id(db_cursor, "CORRUGATE")
    _start(client, order["order_id"], stage_id)
    page = _finish(client, order["order_id"], stage_id, operators="21").get_data(as_text=True)
    assert "1 dan 20 gacha" in page
    _finish(client, order["order_id"], stage_id, operators="6")
    db_cursor.execute("SELECT operators FROM stage_events WHERE order_id = %s;", (order["order_id"],))
    assert db_cursor.fetchone()["operators"] == 6


def test_order_list_tabs_and_search(client, db_cursor):
    order = _create_order(client, db_cursor, code="OLD-7")
    _create_order(client, db_cursor, code="NEW-8")
    db_cursor.execute(
        "UPDATE orders SET completed_at = received_at + INTERVAL '2 days' WHERE order_id = %s;",
        (order["order_id"],),
    )
    db_cursor.connection.commit()

    client.get("/orders")  # shows and clears the "saved" message
    open_tab = client.get("/orders").get_data(as_text=True)
    assert "№ NEW-8" in open_tab and "№ OLD-7" not in open_tab   # only orders in work
    done_tab = client.get("/orders?tab=done").get_data(as_text=True)
    assert "№ OLD-7" in done_tab and "2.0 kunda" in done_tab and "№ NEW-8" not in done_tab
    all_tab = client.get("/orders?tab=all").get_data(as_text=True)
    assert "№ OLD-7" in all_tab and "№ NEW-8" in all_tab
    assert "OLD-7" in client.get("/orders?tab=done&q=old").get_data(as_text=True)
    assert "OLD-7" not in client.get("/orders?tab=done&q=nomatch").get_data(as_text=True)
    assert client.get("/orders?tab=bad&page=abc").status_code == 200
    # the old address still works
    assert client.get("/orders/done").headers["Location"].endswith("/orders?tab=done")


def test_navigation_is_on_every_page(client):
    for url in ("/home", "/orders", "/dashboard", "/profile", "/settings"):
        html = client.get(url).get_data(as_text=True)
        for link in ('href="/home"', 'href="/orders"', 'href="/dashboard"', 'href="/profile"', 'href="/settings"'):
            assert link in html, (url, link)


# ---------- Offset paper of colour and micro orders ----------

def _paper_time(cur, order_id):
    cur.execute("SELECT paper_arrived_at FROM orders WHERE order_id = %s;", (order_id,))
    value = cur.fetchone()["paper_arrived_at"]
    return value.astimezone(WORKSHOP_TZ).strftime("%d.%m %H:%M") if value else None


def test_colour_order_waits_for_paper_until_marked(client, db_cursor):
    order = _create_order(client, db_cursor, code="P-1", box_code="OFFSET")
    page = client.get(f"/orders/{order['order_id']}").get_data(as_text=True)
    assert "Ofset qogʻozi kutilmoqda" in page
    assert "Qogʻoz kutilmoqda" in client.get("/orders").get_data(as_text=True)

    client.post(f"/orders/{order['order_id']}/paper", data={"paper_arrived_at": "2026-10-23T10:00"})
    assert _paper_time(db_cursor, order["order_id"]) == "23.10 10:00"
    page = client.get(f"/orders/{order['order_id']}").get_data(as_text=True)
    assert "Ofset qogʻozi kutilmoqda" not in page


def test_plain_order_has_no_paper_card(client, db_cursor):
    order = _create_order(client, db_cursor, code="P-2")
    page = client.get(f"/orders/{order['order_id']}").get_data(as_text=True)
    assert "qogʻozi kutilmoqda" not in page
    response = client.post(f"/orders/{order['order_id']}/paper", follow_redirects=True)
    assert "belgilab boʻlmaydi" in response.get_data(as_text=True)
    assert _paper_time(db_cursor, order["order_id"]) is None


def test_paper_before_receipt_is_rejected(client, db_cursor):
    order = _create_order(client, db_cursor, code="P-3", box_code="MICRO")
    response = client.post(f"/orders/{order['order_id']}/paper",
                           data={"paper_arrived_at": "2026-10-19T10:00"}, follow_redirects=True)
    assert "qabul qilinishidan oldin" in response.get_data(as_text=True)
    assert _paper_time(db_cursor, order["order_id"]) is None


def test_starting_print_asks_for_paper_and_can_be_left_empty(client, db_cursor):
    order = _create_order(client, db_cursor, code="P-4", box_code="OFFSET")
    offset = _stage_id(db_cursor, "OFFSET")
    form = client.get(f"/orders/{order['order_id']}/stages/{offset}/start").get_data(as_text=True)
    assert "Ofset qogʻozi qachon keldi?" in form

    _start(client, order["order_id"], offset, started_at="2026-10-22T09:00")  # paper left empty
    assert _paper_time(db_cursor, order["order_id"]) is None  # never guessed


def test_paper_time_given_when_printing_starts_is_saved(client, db_cursor):
    order = _create_order(client, db_cursor, code="P-5", box_code="OFFSET")
    offset = _stage_id(db_cursor, "OFFSET")
    client.post(f"/orders/{order['order_id']}/stages/{offset}/start",
                data={"started_at": "2026-10-23T09:00", "paper_arrived_at": "2026-10-22T15:00"})
    assert _paper_time(db_cursor, order["order_id"]) == "22.10 15:00"


def test_paper_cannot_arrive_after_printing_started(client, db_cursor):
    order = _create_order(client, db_cursor, code="P-6", box_code="OFFSET")
    offset = _stage_id(db_cursor, "OFFSET")
    response = client.post(f"/orders/{order['order_id']}/stages/{offset}/start",
                           data={"started_at": "2026-10-22T09:00", "paper_arrived_at": "2026-10-22T15:00"},
                           follow_redirects=True)
    assert "bosma boshlanganidan keyin" in response.get_data(as_text=True)
    db_cursor.execute("SELECT COUNT(*) AS n FROM stage_events WHERE order_id = %s;", (order["order_id"],))
    assert db_cursor.fetchone()["n"] == 0


def test_paper_time_can_be_corrected_on_edit(client, db_cursor):
    order = _create_order(client, db_cursor, code="P-7", box_code="OFFSET")
    client.post(f"/orders/{order['order_id']}/edit", data={
        "order_code": "P-7", "box_type_id": str(order["box_type_id"]), "quantity": "1000",
        "received_at": "2026-10-20T09:00", "finishing": "none",
        "paper_arrived_at": "2026-10-21T08:00",
    })
    assert _paper_time(db_cursor, order["order_id"]) == "21.10 08:00"


# ---------- Sorting the order list ----------

def _codes_on_page(html, codes):
    """The given order codes in the order they appear on the page."""
    return sorted((html.index(f"№ {code}"), code) for code in codes if f"№ {code}" in html)


def _finish_order(cur, code, completed_at):
    cur.execute("UPDATE orders SET completed_at = %s WHERE order_code = %s;", (completed_at, code))
    cur.connection.commit()


def test_orders_sort_by_receipt_both_ways(client, db_cursor):
    for code, day in (("S-1", "20"), ("S-2", "22"), ("S-3", "21")):
        _create_order(client, db_cursor, code=code, received_at=f"2026-10-{day}T09:00")
    codes = ("S-1", "S-2", "S-3")
    newest = client.get("/orders?tab=all&sort=received&dir=desc").get_data(as_text=True)
    assert [c for _, c in _codes_on_page(newest, codes)] == ["S-2", "S-3", "S-1"]
    oldest = client.get("/orders?tab=all&sort=received&dir=asc").get_data(as_text=True)
    assert [c for _, c in _codes_on_page(oldest, codes)] == ["S-1", "S-3", "S-2"]


def test_orders_sort_by_completion_puts_open_orders_last(client, db_cursor):
    for code in ("C-1", "C-2", "C-3"):
        _create_order(client, db_cursor, code=code)
    _finish_order(db_cursor, "C-1", "2026-10-25 10:00+05")
    _finish_order(db_cursor, "C-2", "2026-10-24 10:00+05")
    codes = ("C-1", "C-2", "C-3")
    for direction, expected in (("desc", ["C-1", "C-2", "C-3"]), ("asc", ["C-2", "C-1", "C-3"])):
        html = client.get(f"/orders?tab=all&sort=completed&dir={direction}").get_data(as_text=True)
        assert [c for _, c in _codes_on_page(html, codes)] == expected


def test_unknown_sort_values_fall_back_to_the_default(client, db_cursor):
    _create_order(client, db_cursor, code="X-1")
    response = client.get("/orders?tab=open&sort=completed;DROP TABLE orders&dir=sideways")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "X-1" in html
    assert "Tugagan</a>" not in html   # open orders cannot sort by completion
    assert "Eskidan yangiga" in html   # open orders: oldest first by default
