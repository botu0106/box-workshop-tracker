"""Checkpoint 4: the whole system, end to end, on the test database.

A new order is collected through the web form, its stages are recorded, and the
pipeline then reads the database again: the order shows up in the report page, in the
lead-time estimate and in the statistical analysis. A rejected record changes nothing.
"""
import json

from analysis import data
from analysis.run import analyse
from tests.test_dashboard import _complete_order


def _analysis_from_db(conn, out_dir):
    """Run the analysis pipeline on what is in the test database now."""
    conn.commit()
    return analyse(data.load_tables(conn), out_dir)


def test_new_order_flows_through_to_report_estimate_and_analysis(client, db_cursor, tmp_path):
    before = _analysis_from_db(db_cursor.connection, tmp_path / "before")
    assert before["data_quality"]["orders"] == 0

    # Collection: a new order and all its stages, entered through the web form
    _complete_order(client, db_cursor, "E2E-1")

    # Application: the report page and the estimate use the new record
    page = client.get("/dashboard?period=90").get_data(as_text=True)
    assert "Gofrokarton kesish" in page
    estimate = client.get("/dashboard/estimate?box_code=PLAIN&quantity=1000&finishing=none").get_json()
    assert estimate["days"] > 0

    # Pipeline: the analysis reads the database again and includes the order
    after = _analysis_from_db(db_cursor.connection, tmp_path / "after")
    assert after["data_quality"]["orders"] == 1
    assert after["data_quality"]["completed_orders"] == 1
    saved = json.loads((tmp_path / "after" / "results.json").read_text(encoding="utf-8"))
    assert saved["data_quality"]["stage_records"] == 5   # 4 steps; the press is recorded with the glue roller
    assert (tmp_path / "after" / "report.md").exists()


def test_rejected_record_changes_nothing(client, db_cursor, tmp_path):
    response = client.post("/api/v1/orders", json={"order_code": "BAD", "quantity": -5})
    assert response.status_code == 422
    result = _analysis_from_db(db_cursor.connection, tmp_path / "out")
    assert result["data_quality"]["orders"] == 0
