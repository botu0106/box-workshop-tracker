"""What is happening in the workshop: recent actions and what each machine is doing now.

Nothing extra is stored: the feed is put together from the times already recorded
on orders and stage events.
"""
from .db import get_db

# A press recorded together with the glue roller (same order, same start) is one step:
# it is left out and the glue roller is shown as "Kleyval + press".
EVENTS_SQL = """
WITH steps AS (
    SELECT se.*,
           CASE WHEN s.code = 'MOUNT' AND linked.found THEN 'Kleyval + press' ELSE s.name END AS step_name
    FROM stage_events se
    JOIN stages s USING (stage_id)
    CROSS JOIN LATERAL (
        SELECT EXISTS (
            SELECT 1 FROM stage_events o2 JOIN stages s2 ON s2.stage_id = o2.stage_id
            WHERE o2.order_id = se.order_id AND o2.started_at = se.started_at
              AND s2.code = CASE s.code WHEN 'MOUNT' THEN 'PRESS' WHEN 'PRESS' THEN 'MOUNT' END
        ) AS found
    ) linked
    WHERE NOT (s.code = 'PRESS' AND linked.found)
)
SELECT * FROM (
    SELECT 'order_created' AS kind, o.created_at AS at, o.entered_by AS who,
           o.order_id, o.order_code, NULL AS stage_name,
           o.quantity, NULL::int AS defective, b.name AS box_type
    FROM orders o JOIN box_types b ON b.box_type_id = o.box_type_id
  UNION ALL
    SELECT 'stage_started', se.started_at, se.entered_by,
           o.order_id, o.order_code, se.step_name, NULL, NULL, NULL
    FROM steps se JOIN orders o USING (order_id)
  UNION ALL
    SELECT 'stage_finished', se.finished_at, COALESCE(se.updated_by, se.entered_by),
           o.order_id, o.order_code, se.step_name, se.boxes_completed, se.boxes_defective, NULL
    FROM steps se JOIN orders o USING (order_id)
    WHERE se.finished_at IS NOT NULL
  UNION ALL
    SELECT 'paper', o.paper_arrived_at, COALESCE(o.updated_by, o.entered_by),
           o.order_id, o.order_code, NULL, NULL, NULL, NULL
    FROM orders o WHERE o.paper_arrived_at IS NOT NULL
  UNION ALL
    SELECT 'completed', o.completed_at, o.completed_by,
           o.order_id, o.order_code, NULL, o.quantity, NULL, NULL
    FROM orders o WHERE o.completed_at IS NOT NULL
) events
WHERE at <= now() {user_filter}
ORDER BY at DESC
LIMIT %(limit)s;
"""


def recent(limit=8, username=None):
    """The latest actions, newest first; only one user's actions when a username is given."""
    user_filter = "AND who = %(username)s" if username else ""
    cur = get_db().cursor()
    cur.execute(EVENTS_SQL.format(user_filter=user_filter), {"limit": limit, "username": username})
    return cur.fetchall()


def machines_now():
    """Every machine with the stage running on it now (if any) or when it last finished.

    Stages that use no machine (for example drying) are listed while they are running.
    """
    cur = get_db().cursor()
    cur.execute(
        """
        SELECT m.machine_id, m.machine_type AS title,
               run.order_id, run.order_code, run.stage_name, run.started_at,
               (SELECT MAX(se.finished_at) FROM stage_events se
                 WHERE se.machine_id = m.machine_id) AS last_finished
        FROM machines m
        LEFT JOIN LATERAL (
            SELECT o.order_id, o.order_code, s.name AS stage_name, se.started_at
            FROM stage_events se JOIN orders o USING (order_id) JOIN stages s USING (stage_id)
            WHERE se.machine_id = m.machine_id AND se.finished_at IS NULL
            ORDER BY se.started_at LIMIT 1
        ) run ON TRUE
        WHERE m.active
        UNION ALL
        SELECT NULL, s.name, o.order_id, o.order_code, s.name, se.started_at, NULL
        FROM stage_events se JOIN orders o USING (order_id) JOIN stages s USING (stage_id)
        WHERE se.machine_id IS NULL AND se.finished_at IS NULL
        ORDER BY 6 NULLS LAST, 2;
        """
    )
    return cur.fetchall()
