"""Reading a template. A card may have a back side; its elements take part in
everything the front ones do, and ids are unique across both."""


def all_elements(template):
    if not isinstance(template, dict):
        return []
    back = template.get("back")
    front = list(template.get("elements") or [])
    return front + list((back or {}).get("elements") or []) if isinstance(back, dict) else front


def sides(template):
    """The page-level settings of each side that exists."""
    return [s for s in ((template or {}).get("page"), (template or {}).get("back")) if isinstance(s, dict)]
