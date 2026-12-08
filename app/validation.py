from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

from .i18n import t

MAX_QUANTITY = 10_000_000
WORKSHOP_TZ = ZoneInfo("Asia/Tashkent")
FINISHING_OPTIONS = ("none", "laminate", "lacquer")


def local_now():
    """Current workshop time without tzinfo (the hosting server runs on UTC)."""
    return datetime.now(WORKSHOP_TZ).replace(tzinfo=None)


def to_local(value):
    """Convert a timestamp from the database to workshop time without tzinfo."""
    if value is None:
        return None
    return value.astimezone(WORKSHOP_TZ).replace(tzinfo=None)


def _parse_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_datetime(value):
    try:
        return datetime.fromisoformat(value or "")
    except ValueError:
        return None


def _parse_optional_count(form, field, label, errors):
    raw = form.get(field) or ""
    if raw == "":
        return None
    value = _parse_int(raw)
    if value is None or value < 0:
        errors[field] = t("{label} 0 yoki undan katta butun son boʻlishi kerak.", label=t(label))
        return None
    return value


MAX_OPERATORS = 20


def validate_order(form, valid_box_type_ids, finishing_box_type_ids=frozenset(), now=None):
    """Check order form input. Returns (clean_data, errors).

    finishing_box_type_ids: box types that may have lamination or lacquer.
    """
    now = now or local_now()
    errors = {}
    data = {}

    code = (form.get("order_code") or "").strip().upper()
    if not code:
        errors["order_code"] = t("Buyurtma raqamini kiriting.")
    elif len(code) > 30:
        errors["order_code"] = t("Buyurtma raqami 30 belgidan oshmasligi kerak.")
    data["order_code"] = code

    box_type_id = _parse_int(form.get("box_type_id"))
    if box_type_id not in valid_box_type_ids:
        errors["box_type_id"] = t("Quti turini tanlang.")
    data["box_type_id"] = box_type_id

    quantity = _parse_int(form.get("quantity"))
    if quantity is None or quantity <= 0:
        errors["quantity"] = t("Soni musbat butun son boʻlishi kerak.")
    elif quantity > MAX_QUANTITY:
        errors["quantity"] = t("Soni {limit} dan oshmasligi kerak.", limit=f"{MAX_QUANTITY:,}")
    data["quantity"] = quantity

    received_raw = form.get("received_at") or ""
    received_at = _parse_datetime(received_raw)
    if received_raw == "":
        errors["received_at"] = t("Buyurtma qabul qilingan vaqtni kiriting.")
    elif received_at is None:
        errors["received_at"] = t("Toʻgʻri sana va vaqtni kiriting.")
    elif received_at > now + timedelta(minutes=5):
        errors["received_at"] = t("Qabul qilingan vaqt kelajakda boʻlishi mumkin emas.")
    data["received_at"] = received_at

    promised = None
    promised_raw = form.get("promised_date") or ""
    if promised_raw:
        try:
            promised = date.fromisoformat(promised_raw)
        except ValueError:
            errors["promised_date"] = t("Toʻgʻri sanani kiriting.")
        if promised and received_at and promised < received_at.date():
            errors["promised_date"] = t("Vaʼda qilingan sana qabul qilingan sanadan oldin boʻlishi mumkin emas.")
    data["promised_date"] = promised

    finishing = form.get("finishing") or "none"
    if finishing not in FINISHING_OPTIONS:
        errors["finishing"] = t("Pardoz turini tanlang.")
    elif box_type_id not in finishing_box_type_ids:
        finishing = "none"  # plain and stencil boxes have no lamination or lacquer
    data["finishing"] = finishing

    # Boxes that lock with tabs are not glued, so the gluing stage is skipped
    glued = form.get("glued") or "yes"
    if glued not in ("yes", "no"):
        errors["glued"] = t("Yelimlanadimi yoki yoʻqmi, belgilang.")
    data["glued"] = glued != "no"

    entered_by = (form.get("entered_by") or "").strip()
    if not entered_by:
        errors["entered_by"] = t("Kiritgan shaxs koʻrsatilmagan.")
    data["entered_by"] = entered_by

    return data, errors


def validate_stage_start(form, received_at, now=None):
    """Check the optional start time of a stage. Returns (started_at, error)."""
    now = now or local_now()
    raw = form.get("started_at") or ""
    if raw == "":
        return now, None
    started_at = _parse_datetime(raw)
    if started_at is None:
        return None, t("Boshlanish sana va vaqtini toʻgʻri kiriting.")
    if started_at > now + timedelta(minutes=5):
        return None, t("Boshlanish vaqti kelajakda boʻlishi mumkin emas.")
    if started_at < received_at:
        return None, t("Bosqich buyurtma qabul qilinishidan oldin boshlanishi mumkin emas.")
    return started_at, None


def validate_paper_arrival(form, received_at, now=None, latest=None):
    """Check when the offset paper arrived. Returns (paper_arrived_at, error).

    An empty field means "not known" (None, no error): the time is never guessed.
    latest: the paper cannot arrive after printing has started.
    """
    now = now or local_now()
    raw = form.get("paper_arrived_at") or ""
    if raw == "":
        return None, None
    arrived = _parse_datetime(raw)
    if arrived is None:
        return None, t("Qogʻoz kelgan sana va vaqtni toʻgʻri kiriting.")
    if arrived > now + timedelta(minutes=5):
        return None, t("Qogʻoz kelgan vaqt kelajakda boʻlishi mumkin emas.")
    if received_at and arrived < received_at:
        return None, t("Qogʻoz buyurtma qabul qilinishidan oldin kelgan boʻlishi mumkin emas.")
    if latest and arrived > latest:
        return None, t("Qogʻoz bosma boshlanganidan keyin kelgan boʻlishi mumkin emas.")
    return arrived, None


def validate_stage_finish(form, started_at, quantity, now=None):
    """Check the finish form of a stage. Returns (clean_data, errors).

    An empty finish time means the stage finished now; an empty defect count means 0.
    """
    now = now or local_now()
    errors = {}

    completed = _parse_int(form.get("boxes_completed"))
    if completed is None or completed < 0:
        errors["boxes_completed"] = t("Tayyor qutilar soni 0 yoki undan katta butun son boʻlishi kerak.")
    elif completed > quantity:
        errors["boxes_completed"] = t("Tayyor qutilar buyurtmadagi sondan ({quantity}) koʻp boʻlishi mumkin emas.", quantity=quantity)

    defective = _parse_int(form.get("boxes_defective") or "0")
    if defective is None or defective < 0:
        errors["boxes_defective"] = t("Brak qutilar soni 0 yoki undan katta butun son boʻlishi kerak.")
    elif completed is not None and "boxes_completed" not in errors and defective > completed:
        errors["boxes_defective"] = t("Brak qutilar soni tayyor qutilardan koʻp boʻlishi mumkin emas.")

    operators = None
    if form.get("operators"):
        operators = _parse_int(form.get("operators"))
        if operators is None or not 1 <= operators <= MAX_OPERATORS:
            errors["operators"] = t("Operatorlar soni 1 dan {limit} gacha boʻlishi kerak.", limit=MAX_OPERATORS)

    raw = form.get("finished_at") or ""
    finished_at = now if raw == "" else _parse_datetime(raw)
    if finished_at is None:
        errors["finished_at"] = t("Tugash sana va vaqtini toʻgʻri kiriting.")
    elif finished_at > now + timedelta(minutes=5):
        errors["finished_at"] = t("Tugash vaqti kelajakda boʻlishi mumkin emas.")
    elif finished_at <= started_at:
        errors["finished_at"] = t("Tugash vaqti boshlanish vaqtidan keyin boʻlishi kerak.")

    data = {
        "boxes_completed": completed,
        "boxes_defective": defective,
        "operators": operators,
        "finished_at": finished_at,
    }
    return data, errors


def validate_stage_event(form, orders, valid_stage_ids, valid_machine_ids,
                         allowed_pairs=None, now=None):
    """Check a full stage record (used when correcting a stage on its edit page).

    orders: dict {order_id: received_at} for orders that are still open.
    allowed_pairs: set of (stage_id, machine_id) that are permitted.
    Returns (clean_data, errors).
    """
    now = now or local_now()
    errors = {}
    data = {}

    order_id = _parse_int(form.get("order_id"))
    if order_id not in orders:
        errors["order_id"] = t("Ochiq buyurtmani tanlang.")
    data["order_id"] = order_id

    stage_id = _parse_int(form.get("stage_id"))
    if stage_id not in valid_stage_ids:
        errors["stage_id"] = t("Bosqichni tanlang.")
    data["stage_id"] = stage_id

    machine_id = None
    if form.get("machine_id"):
        machine_id = _parse_int(form.get("machine_id"))
        if machine_id not in valid_machine_ids:
            errors["machine_id"] = t("Stanokni tanlang.")
        elif allowed_pairs is not None and (stage_id, machine_id) not in allowed_pairs:
            errors["machine_id"] = t("Bu stanok tanlangan bosqich uchun ishlatilmaydi.")
    data["machine_id"] = machine_id

    started_at = _parse_datetime(form.get("started_at"))
    if started_at is None:
        errors["started_at"] = t("Boshlanish sana va vaqtini toʻgʻri kiriting.")
    elif started_at > now + timedelta(minutes=5):
        errors["started_at"] = t("Boshlanish vaqti kelajakda boʻlishi mumkin emas.")
    elif order_id in orders and started_at < orders[order_id]:
        errors["started_at"] = t("Bosqich buyurtma qabul qilinishidan oldin boshlanishi mumkin emas.")
    data["started_at"] = started_at

    finished_at = None
    if form.get("finished_at"):
        finished_at = _parse_datetime(form.get("finished_at"))
        if finished_at is None:
            errors["finished_at"] = t("Tugash sana va vaqtini toʻgʻri kiriting.")
        elif finished_at > now + timedelta(minutes=5):
            errors["finished_at"] = t("Tugash vaqti kelajakda boʻlishi mumkin emas.")
        elif started_at and finished_at <= started_at:
            errors["finished_at"] = t("Tugash vaqti boshlanish vaqtidan keyin boʻlishi kerak.")
    data["finished_at"] = finished_at

    operators = None
    if form.get("operators"):
        operators = _parse_int(form.get("operators"))
        if operators is None or not 1 <= operators <= MAX_OPERATORS:
            errors["operators"] = t("Operatorlar soni 1 dan {limit} gacha boʻlishi kerak.", limit=MAX_OPERATORS)
    data["operators"] = operators

    completed = _parse_optional_count(form, "boxes_completed", "Tayyor qutilar soni", errors)
    defective = _parse_optional_count(form, "boxes_defective", "Brak qutilar soni", errors)
    if completed is not None and defective is not None and defective > completed:
        errors["boxes_defective"] = t("Brak qutilar soni tayyor qutilardan koʻp boʻlishi mumkin emas.")
    if finished_at and completed is None and "boxes_completed" not in errors:
        errors["boxes_completed"] = t("Bosqich tugagan boʻlsa, tayyor qutilar sonini kiriting.")
    data["boxes_completed"] = completed
    data["boxes_defective"] = defective

    entry_mode = form.get("entry_mode") or "realtime"
    if entry_mode not in ("realtime", "end_of_day"):
        errors["entry_mode"] = t("Kiritish usulini tanlang.")
    data["entry_mode"] = entry_mode

    entered_by = (form.get("entered_by") or "").strip()
    if not entered_by:
        errors["entered_by"] = t("Kiritgan shaxs koʻrsatilmagan.")
    data["entered_by"] = entered_by

    return data, errors
