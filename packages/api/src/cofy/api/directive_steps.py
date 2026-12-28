"""COFY's five-step directive alphabet: what directive series speak and directive-response strategies respond in."""

from typing import Literal

DirectiveSteps = Literal["--", "-", "0", "+", "++"]

DIRECTIVE_STEPS: tuple[str, ...] = DirectiveSteps.__args__
