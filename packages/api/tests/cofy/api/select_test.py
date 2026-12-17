from typing import Annotated

import pytest
from pydantic import BaseModel, Field

from cofy.api import Option, Select, SelectContext, inject_options, option_provider, options_for

Key = Annotated[str, Field(pattern=r"^[a-z.]+$"), Select("test-options")]


class WithSelect(BaseModel):
    name: Annotated[str, Select("test-options")] = "a.b"
    mapping: dict[Key, int] = {}


@option_provider("test-options")
def _options(context: SelectContext) -> list[Option]:
    return [Option(value=f"{context.slug}.a", label="A"), Option(value=f"{context.slug}.b", label="B")]


def test_the_marker_lands_on_the_field_and_on_a_dict_keys_property_names():
    schema = WithSelect.model_json_schema()

    assert schema["properties"]["name"]["format"] == "select"
    assert schema["properties"]["name"]["x-select"] == "test-options"
    assert schema["properties"]["mapping"]["propertyNames"] == {"format": "select", "x-select": "test-options"}


def test_inject_options_adds_the_providers_options_to_every_marked_node():
    schema = WithSelect.model_json_schema()

    inject_options(schema, SelectContext(slug="demo"))

    expected = {
        "x-options": [{"value": "demo.a", "label": "A"}, {"value": "demo.b", "label": "B"}],
        "enum": ["demo.a", "demo.b"],
    }
    assert schema["properties"]["name"] | expected == schema["properties"]["name"]
    assert (
        schema["properties"]["mapping"]["propertyNames"] | expected == schema["properties"]["mapping"]["propertyNames"]
    )


def test_inject_options_leaves_unmarked_nodes_alone():
    schema = inject_options({"properties": {"plain": {"type": "string"}}}, SelectContext(slug="demo"))

    assert schema == {"properties": {"plain": {"type": "string"}}}


def test_options_for_refuses_an_unregistered_provider():
    with pytest.raises(KeyError, match="no-such-provider"):
        options_for("no-such-provider", SelectContext(slug="demo"))
