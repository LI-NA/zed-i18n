from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from .reviewed_translations import ReviewedTranslation
from .rust_strings import rust_format_placeholders_compatible
from .translation_checks import protected_tokens_match


@dataclass
class ValidationReport:
    missing: list[str] = field(default_factory=list)
    placeholder_mismatches: list[str] = field(default_factory=list)
    protected_token_mismatches: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)
    reviewed_mismatches: list[str] = field(default_factory=list)
    # Reviewed keys that are no longer accepted (renamed or removed upstream).
    # They need a person to migrate or drop them, but they do not fail validation.
    reviewed_stale: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (
            self.missing
            or self.placeholder_mismatches
            or self.protected_token_mismatches
            or self.extra
            or self.reviewed_mismatches
        )


def validate_translations(
    manifest: dict[str, dict[str, object]],
    translations: dict[str, str],
    reviewed: Mapping[str, ReviewedTranslation] | None = None,
) -> ValidationReport:
    report = ValidationReport()
    accepted_sources: set[str] = set()
    for source, entry in manifest.items():
        if entry.get("status") != "accepted":
            continue
        accepted_sources.add(source)
        translation = translations.get(source)
        if translation is None:
            report.missing.append(source)
            continue
        if not rust_format_placeholders_compatible(source, translation):
            report.placeholder_mismatches.append(source)
        if not protected_tokens_match(source, translation):
            report.protected_token_mismatches.append(source)
    for source in sorted(translations):
        if source not in accepted_sources:
            report.extra.append(source)
    for source in sorted(reviewed or {}):
        if source not in accepted_sources:
            report.reviewed_stale.append(source)
            continue
        translation = translations.get(source)
        if translation is not None and translation != reviewed[source].value:
            report.reviewed_mismatches.append(source)
    return report
