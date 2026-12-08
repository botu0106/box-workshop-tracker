-- Safe to run more than once: objects are only created if they do not exist.

-- Reference tables
CREATE TABLE IF NOT EXISTS box_types (
    box_type_id SERIAL PRIMARY KEY,
    code        TEXT UNIQUE NOT NULL,
    name        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stages (
    stage_id SERIAL PRIMARY KEY,
    code     TEXT UNIQUE NOT NULL,
    name     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS machines (
    machine_id   SERIAL PRIMARY KEY,
    code         TEXT UNIQUE NOT NULL,
    machine_type TEXT NOT NULL,
    active       BOOLEAN NOT NULL DEFAULT TRUE
);

-- Which machines can perform which stage
CREATE TABLE IF NOT EXISTS stage_machines (
    stage_id   INT NOT NULL REFERENCES stages(stage_id),
    machine_id INT NOT NULL REFERENCES machines(machine_id),
    PRIMARY KEY (stage_id, machine_id)
);

-- The stages each box type goes through, in workshop order
CREATE TABLE IF NOT EXISTS box_type_routes (
    box_type_id INT NOT NULL REFERENCES box_types(box_type_id),
    stage_id    INT NOT NULL REFERENCES stages(stage_id),
    position    SMALLINT NOT NULL CHECK (position > 0),
    PRIMARY KEY (box_type_id, stage_id)
);

-- Users who can log in (passwords stored only as hashes)
CREATE TABLE IF NOT EXISTS users (
    user_id       SERIAL PRIMARY KEY,
    username      TEXT UNIQUE NOT NULL
                  CHECK (username = lower(username) AND length(username) BETWEEN 3 AND 30),
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'manager' CHECK (role IN ('manager', 'owner')),
    active        BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Orders
CREATE TABLE IF NOT EXISTS orders (
    order_id               SERIAL PRIMARY KEY,
    order_code             TEXT UNIQUE NOT NULL,
    box_type_id            INT NOT NULL REFERENCES box_types(box_type_id),
    quantity               INT NOT NULL CHECK (quantity > 0),
    received_at            TIMESTAMPTZ NOT NULL,
    promised_date          DATE,
    finishing              TEXT NOT NULL DEFAULT 'none'
                           CHECK (finishing IN ('none', 'laminate', 'lacquer')),
    paper_arrived_at       TIMESTAMPTZ,
    open_orders_at_receipt INT NOT NULL CHECK (open_orders_at_receipt >= 0),
    completed_at           TIMESTAMPTZ,
    completed_by           TEXT,
    entered_by             TEXT NOT NULL,
    source                 TEXT NOT NULL DEFAULT 'web_form',
    created_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (completed_at IS NULL OR completed_at >= received_at)
);

-- Added after the first release: keep existing databases in step
ALTER TABLE orders ADD COLUMN IF NOT EXISTS completed_by TEXT;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS finishing TEXT NOT NULL DEFAULT 'none'
    CHECK (finishing IN ('none', 'laminate', 'lacquer'));
ALTER TABLE orders ADD COLUMN IF NOT EXISTS updated_by TEXT;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;
-- Material stock is no longer asked (December 2026): colour and micro orders simply wait
-- for their printing paper, which shows as the time before the first stage starts
ALTER TABLE orders DROP COLUMN IF EXISTS material_in_stock;
ALTER TABLE orders DROP COLUMN IF EXISTS material_received_at;
-- Colour and micro boxes: offset paper is ordered for every order after the client's
-- deposit; its arrival time splits the wait into "waiting for paper" and "waiting in queue"
ALTER TABLE orders ADD COLUMN IF NOT EXISTS paper_arrived_at TIMESTAMPTZ;
ALTER TABLE orders DROP CONSTRAINT IF EXISTS orders_paper_after_receipt;
ALTER TABLE orders ADD CONSTRAINT orders_paper_after_receipt
    CHECK (paper_arrived_at IS NULL OR paper_arrived_at >= received_at);
-- Some boxes lock with tabs instead of glue: those orders skip the gluing stage
ALTER TABLE orders ADD COLUMN IF NOT EXISTS glued BOOLEAN NOT NULL DEFAULT TRUE;

-- Production stage events
CREATE TABLE IF NOT EXISTS stage_events (
    stage_event_id  SERIAL PRIMARY KEY,
    order_id        INT NOT NULL REFERENCES orders(order_id),
    stage_id        INT NOT NULL REFERENCES stages(stage_id),
    machine_id      INT REFERENCES machines(machine_id),
    started_at      TIMESTAMPTZ NOT NULL,
    finished_at     TIMESTAMPTZ,
    operators       SMALLINT CHECK (operators BETWEEN 1 AND 20),
    boxes_completed INT CHECK (boxes_completed >= 0),
    boxes_defective INT CHECK (boxes_defective >= 0),
    entry_mode      TEXT NOT NULL DEFAULT 'realtime'
                    CHECK (entry_mode IN ('realtime', 'end_of_day')),
    entered_by      TEXT NOT NULL,
    source          TEXT NOT NULL DEFAULT 'web_form',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_by      TEXT,
    updated_at      TIMESTAMPTZ,
    CHECK (finished_at IS NULL OR finished_at > started_at),
    CHECK (boxes_defective IS NULL OR boxes_completed IS NULL
           OR boxes_defective <= boxes_completed),
    FOREIGN KEY (stage_id, machine_id) REFERENCES stage_machines(stage_id, machine_id)
);

CREATE INDEX IF NOT EXISTS idx_stage_events_order   ON stage_events(order_id);
CREATE INDEX IF NOT EXISTS idx_stage_events_started ON stage_events(started_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_orders_code_ci ON orders (UPPER(order_code));
-- Each stage is recorded at most once per order
CREATE UNIQUE INDEX IF NOT EXISTS uq_stage_per_order ON stage_events(order_id, stage_id);

-- Urgent orders can have more than two operators (manager's request, Nov 2026)
ALTER TABLE stage_events DROP CONSTRAINT IF EXISTS stage_events_operators_check;
ALTER TABLE stage_events ADD CONSTRAINT stage_events_operators_check
    CHECK (operators BETWEEN 1 AND 20);

-- Personal settings and account information (redesign, Dec 2026)
ALTER TABLE users ADD COLUMN IF NOT EXISTS theme TEXT NOT NULL DEFAULT 'light';
ALTER TABLE users ADD COLUMN IF NOT EXISTS language TEXT NOT NULL DEFAULT 'uz';
ALTER TABLE users ADD COLUMN IF NOT EXISTS menu_collapsed BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS compact_cards BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS last_login_at TIMESTAMPTZ;
ALTER TABLE users ADD COLUMN IF NOT EXISTS password_changed_at TIMESTAMPTZ;
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_theme_check;
ALTER TABLE users ADD CONSTRAINT users_theme_check CHECK (theme IN ('light', 'dark', 'auto'));
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_language_check;
ALTER TABLE users ADD CONSTRAINT users_language_check CHECK (language IN ('uz', 'en'));
