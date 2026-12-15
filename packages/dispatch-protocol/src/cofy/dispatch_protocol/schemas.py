"""The wire format as JSON Schemas, for device implementations in other languages than Python."""

from .messages import ControllerStatus, LeaseMessage, StateMessage, StatusMessage

SCHEMAS: dict[str, dict] = {
    "lease": LeaseMessage.model_json_schema(),
    "state": StateMessage.model_json_schema(),
    "status": StatusMessage.model_json_schema(),
    "controller": ControllerStatus.model_json_schema(),
}
"""One schema per topic leaf, by leaf name."""
