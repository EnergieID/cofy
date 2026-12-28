import re

SCHEMA_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def validate_schema_name(schema: str) -> str:
    """The schema name, if it is safe to interpolate into quoted DDL; anything else is refused."""
    if not SCHEMA_PATTERN.fullmatch(schema):
        raise ValueError(f"Not a usable schema name: {schema!r}")
    return schema
