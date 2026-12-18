"""Every tunable value in one place, with its type, default and limits.

A school overrides a key by saving a :class:`apps.core.models.SchoolSetting`
row; a key with no row uses the default here. Defaults equal the constants the
code used before the registry existed, so behaviour only changes when someone
changes a setting.

Read settings once per request (or per compute run) with :func:`load_settings`
and pass the result down, rather than calling :func:`get_setting` in a loop.
"""

from typing import Any, NamedTuple

from django.conf import settings as django_settings


class Spec(NamedTuple):
    type: str  # bool | int | float | str | choice | list | grade_bands | component_percents
    default: Any  # a value, or a callable returning one (read at call time)
    min: float | None = None
    max: float | None = None
    group: str = ""
    choices: tuple = ()


#: Rules that run when nothing is configured. Attendance and fee rules are not
#: listed: they follow feature.attendance and feature.fees instead.
DEFAULT_RULES = ["R01", "R02", "R04", "R05", "R12", "R13", "R14", "R15"]

DEFAULT_GRADE_BANDS = [
    ["A1", 91], ["A2", 81], ["B1", 71], ["B2", 61],
    ["C1", 51], ["C2", 41], ["D", 33], ["E", 0],
]

AI_PROVIDERS = ("disabled", "gemini", "openai_compatible", "ollama")

REGISTRY: dict[str, Spec] = {
    "feature.fees": Spec("bool", lambda: django_settings.FEATURE_FEES, group="features"),
    "feature.attendance": Spec("bool", lambda: django_settings.FEATURE_ATTENDANCE, group="features"),
    "result.passing_percentage": Spec("float", 33, 0, 100, "results"),
    "result.grade_bands": Spec("grade_bands", DEFAULT_GRADE_BANDS, group="results"),
    # Off: students see only published results. The demo seed turns it on.
    "result.show_unpublished_to_students": Spec("bool", False, group="results"),
    "rules.enabled": Spec("list", DEFAULT_RULES, group="rules"),
    "rules.r13.min_subjects": Spec("int", 3, 2, 20, "rules"),
    "rules.r13.high_avg": Spec("float", 75, 0, 100, "rules"),
    "rules.r13.low_score": Spec("float", 25, 0, 100, "rules"),
    "rules.r14.min_students": Spec("int", 10, 2, 500, "rules"),
    "marks.allow_edit_after_compute": Spec("bool", False, group="marks"),
    # Empty: the college's own name is shown.
    "college.display_name": Spec("str", "", 0, 120, "college"),
    # What one study period is called: "Semester", "Year", "Trimester".
    "college.term_label": Spec("str", "Semester", 1, 30, "college"),
    "ai.provider": Spec("choice", "disabled", group="ai", choices=AI_PROVIDERS),
    "ai.model": Spec("str", "", 0, 80, "ai"),
    "ai.allow_external": Spec("bool", False, group="ai"),
    # Read pages with Tesseract on the server and send the model only the text.
    "ai.ocr": Spec("bool", False, group="ai"),
    # Messages one student may send the study assistant per day. 0 turns it off.
    "ai.student_chat_daily_limit": Spec("int", 15, 0, 500, "ai"),
    "analysis.max_pages": Spec("int", 20, 1, 100, "analysis"),
    "analysis.max_file_mb": Spec("int", 10, 1, 50, "analysis"),
    "analysis.daily_cap": Spec("int", 3, 0, 100, "analysis"),
    "analysis.keep_files": Spec("bool", False, group="analysis"),
    "analysis.run_timeout_s": Spec("int", 300, 10, 3600, "analysis"),
    "analysis.max_llm_calls": Spec("int", 12, 1, 100, "analysis"),
    "analysis.daily_cap_per_teacher": Spec("int", 5, 0, 500, "analysis"),
    "auth.max_failed_logins": Spec("int", 5, 3, 50, "auth"),
    "fees.allow_partial": Spec("bool", True, group="fees"),
    "fees.block_results": Spec("bool", False, group="fees"),
    "grading.component_min_percent": Spec(
        "component_percents", {"internal": 33, "external": 33, "practical": 33}, group="grading"
    ),
    "grading.total_min_percent": Spec("float", 33, 0, 100, "grading"),
    "grading.backlog_counts_in_sgpa": Spec("bool", True, group="grading"),
    "queries.window_days": Spec("int", 7, 0, 90, "queries"),
    "queries.reevaluation_fee_paise": Spec("int", 0, 0, 10_000_000, "queries"),
    "copy_view.enabled": Spec("bool", False, group="copy_view"),
    "copy_view.days_available": Spec("int", 3, 1, 60, "copy_view"),
}


class InvalidSetting(ValueError):
    pass


def default_for(key):
    spec = REGISTRY[key]
    value = spec.default() if callable(spec.default) else spec.default
    # Lists are mutable; never hand out the module-level default itself.
    return value.copy() if isinstance(value, (list, dict)) else value


def validate(key, value):
    """Returns ``value`` cleaned to the key's type, or raises InvalidSetting."""
    if key not in REGISTRY:
        raise InvalidSetting(f"Unknown setting '{key}'.")
    spec = REGISTRY[key]
    kind = spec.type

    def in_range(number):
        if spec.min is not None and number < spec.min:
            raise InvalidSetting(f"{key} must be at least {spec.min}.")
        if spec.max is not None and number > spec.max:
            raise InvalidSetting(f"{key} must be at most {spec.max}.")
        return number

    if kind == "bool":
        if not isinstance(value, bool):
            raise InvalidSetting(f"{key} must be true or false.")
        return value
    if kind == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidSetting(f"{key} must be a whole number.")
        return in_range(value)
    if kind == "float":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise InvalidSetting(f"{key} must be a number.")
        return in_range(value)
    if kind == "str":
        if not isinstance(value, str):
            raise InvalidSetting(f"{key} must be text.")
        value = value.strip()
        in_range(len(value))
        return value
    if kind == "choice":
        if value not in spec.choices:
            raise InvalidSetting(f"{key} must be one of: {', '.join(spec.choices)}.")
        return value
    if kind == "list":
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise InvalidSetting(f"{key} must be a list of text values.")
        if key == "rules.enabled":
            from apps.validation.rules import REGISTRY as RULES

            unknown = [v for v in value if v not in RULES]
            if unknown:
                raise InvalidSetting(f"Unknown rule code(s): {', '.join(unknown)}.")
        return value
    if kind == "component_percents":
        parts = ("internal", "external", "practical")
        if (
            not isinstance(value, dict)
            or set(value) != set(parts)
            or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 100
                for v in value.values()
            )
        ):
            raise InvalidSetting(f"{key} needs internal, external and practical, each 0 to 100.")
        return value
    if kind == "grade_bands":
        if not isinstance(value, list) or not value:
            raise InvalidSetting(f"{key} must be a list of [grade, minimum percent] pairs.")
        cleaned = []
        for item in value:
            if (
                not isinstance(item, list)
                or len(item) != 2
                or not isinstance(item[0], str)
                or isinstance(item[1], bool)
                or not isinstance(item[1], (int, float))
                or not 0 <= item[1] <= 100
            ):
                raise InvalidSetting(f"{key}: each band is [grade, minimum percent 0-100].")
            cleaned.append([item[0], item[1]])
        if not any(minimum == 0 for _, minimum in cleaned):
            raise InvalidSetting(f"{key}: one band must start at 0 so every score has a grade.")
        return sorted(cleaned, key=lambda band: -band[1])
    raise InvalidSetting(f"{key} has an unsupported type.")  # pragma: no cover


def load_settings(school):
    """Every setting for ``school`` as a plain dict: overrides on top of defaults."""
    from .models import SchoolSetting

    values = {key: default_for(key) for key in REGISTRY}
    if school is not None:
        for key, value in SchoolSetting.objects.filter(school=school).values_list("key", "value"):
            if key in REGISTRY:
                values[key] = value
    return values


def get_setting(school, key):
    from .models import SchoolSetting

    if key not in REGISTRY:
        raise KeyError(key)
    if school is not None:
        row = SchoolSetting.objects.filter(school=school, key=key).values_list("value", flat=True).first()
        if row is not None:
            return row
    return default_for(key)


def college_name(school):
    """The name shown to people: the override when set, else the school's own."""
    return get_setting(school, "college.display_name") or school.name


def term_label(school):
    return get_setting(school, "college.term_label")


def feature_on(name, school=None):
    """Whether ``feature.<name>`` is on for ``school`` (the env default without one)."""
    return bool(get_setting(school, f"feature.{name}"))
