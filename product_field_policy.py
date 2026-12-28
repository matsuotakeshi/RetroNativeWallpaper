"""Field validation rules provided only by this product."""

import re


def parse_executables(value):
    if isinstance(value, str):
        value = [line.strip() for line in value.splitlines() if line.strip()]
    if not isinstance(value, (list, tuple)):
        raise ValueError()
    if any(
        not isinstance(name, str)
        or not name.strip().casefold().endswith(".exe")
        or len(name.strip()) <= 4
        or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
        for name in value
    ):
        raise ValueError()
    return list({name.strip().casefold(): name.strip() for name in value}.values())


PRODUCT_FIELD_PARSERS = {"executables": parse_executables}
PRODUCT_FIELD_RULES = {"executables": "パスを含まないEXEファイル名を1行に1つ"}
