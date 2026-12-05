"""Page model shared by all page sources."""

from __future__ import annotations

from dataclasses import dataclass, field

from .const import TOGGLEABLE_DOMAINS


def _domain(entity_id: str) -> str:
    return entity_id.split(".", 1)[0]


@dataclass(frozen=True)
class RowConfig:
    """One row: an entity plus optional display overrides."""

    entity_id: str
    label: str | None = None
    icon: str | None = None


@dataclass(frozen=True)
class PageConfig:
    """One page of the panel."""

    title: str
    rows: tuple[RowConfig, ...] = ()
    ok_target: str | None = None
    hold_target: str | None = None
    notice: str | None = None
    entity_ids: tuple[str, ...] = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "entity_ids", tuple(r.entity_id for r in self.rows))

    def resolved_ok_target(self) -> str | None:
        """Explicit OK target, else the first toggleable entity on the page."""
        if self.ok_target:
            return self.ok_target
        return next((e for e in self.entity_ids if _domain(e) in TOGGLEABLE_DOMAINS), None)

    def resolved_hold_target(self) -> str | None:
        """Explicit hold target, else the OK target if it is a light, else the first light."""
        if self.hold_target:
            return self.hold_target
        ok = self.resolved_ok_target()
        if ok and _domain(ok) == "light":
            return ok
        return next((e for e in self.entity_ids if _domain(e) == "light"), None)
