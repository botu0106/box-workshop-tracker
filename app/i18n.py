"""Interface language: Uzbek (the original text) and English.

Every user-facing text is written in Uzbek and wrapped in t() (in templates: _()).
English translations live in the EN dictionary; a text without a translation falls
back to Uzbek, and a test checks that no translation is missing.
"""
from flask import g, has_request_context, session

LANGUAGES = ("uz", "en")
DEFAULT_LANGUAGE = "uz"


def current_language():
    if has_request_context():
        user = getattr(g, "user", None)
        if user and user.get("language") in LANGUAGES:
            return user["language"]
        if session.get("lang") in LANGUAGES:
            return session["lang"]
    return DEFAULT_LANGUAGE


def t(text, **values):
    """Translate an Uzbek text to the current language and fill in {placeholders}."""
    if current_language() == "en":
        if values.get("n") == 1 and text in EN_ONE:
            text = EN_ONE[text]
        else:
            text = EN.get(text, text)
    return text.format(**values) if values else text


MONTHS = {
    "uz": ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun",
           "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"],
    "en": ["January", "February", "March", "April", "May", "June",
           "July", "August", "September", "October", "November", "December"],
}
WEEKDAYS = {
    "uz": ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
}


def month_name(month):
    return MONTHS[current_language()][month - 1]


def long_date(value):
    """'Dushanba, 7-dekabr' / 'Monday, 7 December'."""
    lang = current_language()
    day = WEEKDAYS[lang][value.weekday()]
    month = MONTHS[lang][value.month - 1]
    if lang == "en":
        return f"{day}, {value.day} {month}"
    return f"{day}, {value.day}-{month.lower()}"


def current_theme():
    """'light', 'dark' or 'auto': the user's setting, or the visitor's choice on public pages."""
    user = getattr(g, "user", None) if has_request_context() else None
    if user and user.get("theme"):
        return user["theme"]
    if has_request_context() and session.get("theme") in ("light", "dark"):
        return session["theme"]
    return "light"


def init_app(app):
    app.jinja_env.globals.update(_=t, month_name=month_name, long_date=long_date,
                                 current_language=current_language, current_theme=current_theme)


from .translations_en import EN, EN_ONE  # noqa: E402  (kept at the end: it is only data)
