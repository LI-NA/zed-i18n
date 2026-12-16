from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import re
import shutil
from typing import Any

from .config import manifest_source_path
from .context_groups import (
    build_context_groups,
    context_groups_by_source,
    preferred_occurrence_from_context,
    source_batches_for_context_groups,
)
from .reviewed_translations import load_reviewed_translations
from .rust_strings import rust_format_placeholders_compatible
from .translation_checks import protected_tokens_match
from .version_references import (
    VersionReferenceIndex,
    VersionReferenceLoadResult,
    load_version_references,
)
from .vscode_loc import (
    VscodeTranslationIndex,
    find_vscode_references,
    load_vscode_translation_memory,
)


@dataclass
class PrepareTranslationReport:
    language: str
    source_count: int
    batch_count: int
    output_dir: str
    batches: list[str] = field(default_factory=list)
    reviewed_skipped: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class PrepareTranslationOptions:
    batch_size: int = 40
    context_lines: int = 12
    missing_only: bool = True
    output_dir: Path | None = None
    prompt_path: Path | None = None
    vscode_loc_root: Path | None = None
    vscode_source_root: Path | None = None
    vscode_reference_count: int = 3
    current_version: str | None = None

    def __post_init__(self) -> None:
        if self.batch_size <= 0:
            raise ValueError("batch size must be positive")
        if self.context_lines < 0:
            raise ValueError("context lines must be zero or positive")


@dataclass
class MergeTranslationReport:
    language: str
    merged: list[str] = field(default_factory=list)
    null_values: list[str] = field(default_factory=list)
    unknown_sources: list[str] = field(default_factory=list)
    invalid_values: list[str] = field(default_factory=list)
    placeholder_mismatches: list[str] = field(default_factory=list)
    protected_token_mismatches: list[str] = field(default_factory=list)
    reviewed_kept: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (
            self.unknown_sources
            or self.invalid_values
            or self.placeholder_mismatches
            or self.protected_token_mismatches
        )


@dataclass
class CleanupTranslationReport:
    language: str
    output_dir: str
    removed: bool


def prepare_translation_batches(
    root: Path,
    language: str,
    zed_root: Path,
    options: PrepareTranslationOptions | None = None,
) -> PrepareTranslationReport:
    options = options or PrepareTranslationOptions()
    version_references = (
        load_version_references(root, options.current_version)
        if options.current_version is not None
        else VersionReferenceLoadResult.disabled()
    )
    manifest = _read_json(root / "manifest" / "ui-strings.json")
    translations = _read_json_if_exists(root / "translations" / f"{language}.json")
    output_dir = options.output_dir or root / "reports" / "translation" / language
    _reject_version_report_overlap(root, output_dir)
    prompt_path = options.prompt_path or root / "prompts" / "translation" / f"{language}.md"
    prompt_used = prompt_path if prompt_path.exists() else root / "prompts" / "translation" / "TEMPLATE.md"
    base_prompt = prompt_used.read_text(encoding="utf-8") if prompt_used.exists() else ""
    base_prompt = base_prompt.replace("{language}", language)
    glossary_prompt = "" if _has_internal_glossary(base_prompt) else _language_glossary_prompt(root, language)
    if glossary_prompt:
        base_prompt = "\n\n".join(part for part in [base_prompt.strip(), glossary_prompt] if part)

    reviewed = load_reviewed_translations(root, language)
    candidate_sources = _sources_to_translate(manifest, translations, options.missing_only)
    # Reviewed translations are settled by a person, so no agent batch should retranslate them.
    reviewed_skipped = [source for source in candidate_sources if source in reviewed]
    sources = [source for source in candidate_sources if source not in reviewed]
    context_groups = build_context_groups(zed_root, manifest, translations)
    contexts_by_source = context_groups_by_source(context_groups, sources)
    batches = source_batches_for_context_groups(
        sources,
        manifest,
        context_groups,
        options.batch_size,
    )
    vscode_memory = (
        VscodeTranslationIndex(
            load_vscode_translation_memory(
                options.vscode_loc_root,
                language,
                options.vscode_source_root,
            )
        )
        if options.vscode_loc_root is not None
        and options.vscode_loc_root.exists()
        and options.vscode_reference_count > 0
        else None
    )

    cleanup_translation_workspace(root, language, output_dir)
    batch_dir = output_dir / "batches"
    prompt_dir = output_dir / "prompts"
    result_dir = output_dir / "results"
    batch_dir.mkdir(parents=True, exist_ok=True)
    prompt_dir.mkdir(parents=True, exist_ok=True)
    result_dir.mkdir(parents=True, exist_ok=True)

    plan_batches: list[dict[str, Any]] = []
    reference_sources: set[str] = set()
    for batch_index, batch_sources in enumerate(batches, start=1):
        batch_file = batch_dir / f"batch-{batch_index:03d}.json"
        prompt_file = prompt_dir / f"batch-{batch_index:03d}.md"
        result_file = result_dir / f"batch-{batch_index:03d}.json"
        entries: list[dict[str, Any]] = []
        for source in batch_sources:
            entry = _translation_entry(
                source,
                manifest[source],
                zed_root,
                options.context_lines,
                vscode_memory,
                options.vscode_reference_count,
                contexts_by_source.get(source),
                version_references.index,
                language,
            )
            entries.append(entry)
            if "previous_version_references" in entry:
                reference_sources.add(source)
        batch_payload = {
            "language": language,
            "batch_index": batch_index,
            "batch_count": len(batches),
            "entries": entries,
            "output": {
                "result_file": _relative_to_root(root, result_file),
                "format": {"source": "translation"},
                "null_means": "Skip this source and leave it untranslated for manual review.",
            },
        }
        _write_json(batch_file, batch_payload)
        prompt_file.write_text(
            _batch_prompt(base_prompt, batch_payload),
            encoding="utf-8",
        )
        plan_batches.append(
            {
                "batch_file": _relative_to_root(root, batch_file),
                "prompt_file": _relative_to_root(root, prompt_file),
                "result_file": _relative_to_root(root, result_file),
                "source_count": len(entries),
            }
        )

    agent_workflow = [
        "Give each prompt_file to one translation agent.",
        "Each agent returns only JSON using the original source strings as keys.",
        "Save each agent JSON response to the matching result_file.",
    ]
    if options.missing_only:
        agent_workflow.extend(
            [
                "Collect only generated batch entry keys into a new-key-only review artifact.",
                "Run partial validation against the generated batch source set.",
            ]
        )
    else:
        agent_workflow.extend(
            [
                f"Run zed-i18n merge-translation --language {language} "
                f"--results-dir {_relative_to_root(root, result_dir)} "
                "--output <translation-output.json>.",
                f"Run zed-i18n validate --language {language} only after intentionally "
                f"updating translations/{language}.json.",
            ]
        )

    plan = {
        "language": language,
        "source_count": len(sources),
        "reviewed_skipped_count": len(reviewed_skipped),
        "reviewed_skipped": reviewed_skipped,
        "batch_count": len(batches),
        "missing_only": options.missing_only,
        "context_lines": options.context_lines,
        "prompt_path": _relative_to_root(root, prompt_used),
        "batches": plan_batches,
        "agent_workflow": agent_workflow,
        "version_diff": {
            "status": version_references.status,
            "path": version_references.path,
            "reference_source_count": len(reference_sources),
            "warnings": list(version_references.warnings),
        },
    }
    _write_json(output_dir / "plan.json", plan)
    return PrepareTranslationReport(
        language=language,
        source_count=len(sources),
        batch_count=len(batches),
        output_dir=_relative_to_root(root, output_dir),
        batches=[batch["batch_file"] for batch in plan_batches],
        reviewed_skipped=reviewed_skipped,
    )


def merge_translation_results(
    root: Path,
    language: str,
    results_dir: Path | None = None,
    output_path: Path | None = None,
) -> MergeTranslationReport:
    manifest = _read_json(root / "manifest" / "ui-strings.json")
    translations_path = root / "translations" / f"{language}.json"
    output_path = output_path or translations_path
    translations = _read_json_if_exists(translations_path)
    reviewed = load_reviewed_translations(root, language)
    accepted_sources = {
        source for source, entry in manifest.items() if entry.get("status") == "accepted"
    }
    results_dir = results_dir or root / "reports" / "translation" / language / "results"
    report = MergeTranslationReport(language=language)
    if not results_dir.is_dir():
        raise ValueError(f"translation results directory does not exist: {results_dir}")
    result_files = sorted(results_dir.glob("*.json"))
    if not result_files:
        raise ValueError(f"no translation result JSON files found in {results_dir}")

    for source in sorted(reviewed):
        if source not in accepted_sources:
            continue
        if translations.get(source) != reviewed[source].value:
            translations[source] = reviewed[source].value
            report.reviewed_kept.append(source)

    for result_file in result_files:
        result = _read_json(result_file)
        for source, translation in result.items():
            if source not in accepted_sources:
                report.unknown_sources.append(source)
                continue
            if source in reviewed:
                if source not in report.reviewed_kept:
                    report.reviewed_kept.append(source)
                continue
            if translation is None:
                report.null_values.append(source)
                continue
            if not isinstance(translation, str):
                report.invalid_values.append(source)
                continue
            if not rust_format_placeholders_compatible(source, translation):
                report.placeholder_mismatches.append(source)
                continue
            if not protected_tokens_match(source, translation):
                report.protected_token_mismatches.append(source)
                continue
            translations[source] = translation
            report.merged.append(source)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    _write_json(output_path, translations)
    _write_json(results_dir.parent / "merge-summary.json", asdict(report))
    return report


def cleanup_translation_workspace(
    root: Path,
    language: str,
    output_dir: Path | None = None,
) -> CleanupTranslationReport:
    output_dir = output_dir or root / "reports" / "translation" / language
    output_dir = _safe_translation_workspace(root, language, output_dir)
    removed = output_dir.exists()
    if removed:
        shutil.rmtree(output_dir)
    return CleanupTranslationReport(
        language=language,
        output_dir=_relative_to_root(root, output_dir),
        removed=removed,
    )


def _sources_to_translate(
    manifest: dict[str, dict[str, Any]],
    translations: dict[str, str],
    missing_only: bool,
) -> list[str]:
    sources: list[str] = []
    for source in sorted(manifest):
        entry = manifest[source]
        if entry.get("status") != "accepted":
            continue
        if missing_only and source in translations:
            continue
        sources.append(source)
    return sources


def _translation_entry(
    source: str,
    manifest_entry: dict[str, Any],
    zed_root: Path,
    context_lines: int,
    vscode_memory: VscodeTranslationIndex | None = None,
    vscode_reference_count: int = 3,
    context_group: dict[str, Any] | None = None,
    version_reference_index: VersionReferenceIndex | None = None,
    language: str | None = None,
) -> dict[str, Any]:
    occurrences = manifest_entry.get("occurrences", [])
    first_occurrence = (
        preferred_occurrence_from_context(context_group, source)
        or (occurrences[0] if occurrences else {})
    )
    entry = {
        "source": source,
        "kind": first_occurrence.get("kind", ""),
        "call": first_occurrence.get("call", ""),
        "occurrences": occurrences,
        "code_context": _code_context(zed_root, first_occurrence, context_lines),
    }
    if translation_note := first_occurrence.get("translation_note"):
        entry["translation_note"] = translation_note
    if context_group:
        entry["context_group"] = context_group
    if vscode_memory and _source_can_use_vscode_references(source):
        references = find_vscode_references(
            source,
            vscode_memory,
            limit=vscode_reference_count,
            min_score=0.86,
        )
        if references:
            entry["vscode_references"] = references
    if version_reference_index is not None and language is not None:
        previous_references = version_reference_index.references_for(
            source,
            language,
            occurrences,
        )
        if previous_references:
            entry["previous_version_references"] = previous_references
    return entry


def _source_can_use_vscode_references(source: str) -> bool:
    stripped = source.strip()
    if len(stripped) < 3:
        return False
    if stripped[0] in "\"'`#([{<" or stripped[-1] in "\"'`)]}>":
        return False
    if "/" in stripped or "\\" in stripped or "_" in stripped:
        return False
    if re.fullmatch(r"[a-z0-9]+(?:[-.][a-z0-9]+)+", stripped):
        return False
    words = re.findall(r"[A-Za-z]+", stripped)
    if not words:
        return False
    if len(words) == 1 and words[0].islower():
        return False
    return True


def _code_context(
    zed_root: Path,
    occurrence: dict[str, Any],
    context_lines: int,
) -> str:
    file = occurrence.get("file")
    line = occurrence.get("line")
    if not isinstance(file, str) or not isinstance(line, int):
        return ""
    source_path = manifest_source_path(zed_root, file)
    if not source_path.exists():
        return ""
    lines = source_path.read_text(encoding="utf-8").splitlines()
    start = max(1, line - context_lines)
    end = min(len(lines), line + context_lines)
    width = len(str(end))
    return "\n".join(
        f"{line_number:>{width}}: {lines[line_number - 1]}"
        for line_number in range(start, end + 1)
    )


def _batch_prompt(base_prompt: str, batch_payload: dict[str, Any]) -> str:
    return "\n\n".join(
        part
        for part in [
            base_prompt.strip(),
            "## Agent Batch Instructions\n"
            "Translate only the entries in this batch. Return only JSON. "
            "Use each `source` value as the exact JSON key. "
            "Use `null` when the item should be left for manual review. "
            "When an entry has `vscode_references`, treat them as VS Code language-pack "
            "translation-memory hints, not mandatory replacements. "
            "`previous_version_references` are optional historical translation hints and do "
            "not guarantee equivalent meaning. Decide whether to reuse, adapt, or ignore "
            "them using the current source, code context, context group, style guide, and "
            "glossary; current placeholders and protected tokens win, and only the current "
            "source key may be output. "
            "When an entry has `context_group`, use the grouped title/description/option, "
            "connected-line context, or prompt-component context to keep related translations "
            "consistent, but still output only the exact `source` keys listed in this batch's "
            "`entries`. For `settings_enum_variant_label` and "
            "`settings_enum_discriminant_label`, treat the source as a visible settings option "
            "label; use sibling options and any `source_comment` in `context_group` before "
            "choosing a glossary row, and keep the label compact. "
            "Save the JSON response to the `output.result_file` path after translation.",
            "## Batch Payload\n"
            "```json\n"
            f"{json.dumps(batch_payload, ensure_ascii=False, indent=2, sort_keys=True)}\n"
            "```",
        ]
        if part
    )


def _language_glossary_prompt(root: Path, language: str) -> str:
    glossary_dir = root / "prompts" / "translation" / "glossary"
    candidates = [glossary_dir / f"{language}.md", glossary_dir / f"{language.lower()}.md"]
    if "-" in language:
        candidates.append(glossary_dir / f"{language.split('-', 1)[0]}.md")
    for path in candidates:
        if path.exists():
            return path.read_text(encoding="utf-8").strip()
    return ""


def _has_internal_glossary(prompt: str) -> bool:
    return any(line.strip().startswith("## GLOSSARY") for line in prompt.splitlines())


def _relative_to_root(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_json_if_exists(path: Path) -> dict:
    if not path.exists():
        return {}
    return _read_json(path)


def _reject_version_report_overlap(
    root: Path,
    output_dir: Path,
) -> None:
    lexical_version_diff_dir = _absolute_without_resolving_links(
        root / "reports" / "version-diff"
    )
    lexical_target = _absolute_without_resolving_links(output_dir)
    if _paths_overlap(lexical_version_diff_dir, lexical_target):
        raise ValueError(
            "translation output directory must not overlap the reserved version-diff report tree"
        )

    try:
        resolved_target = output_dir.resolve()
    except (OSError, RuntimeError):
        return
    protected_paths = _resolved_version_diff_paths(lexical_version_diff_dir)
    if any(_paths_overlap(path, resolved_target) for path in protected_paths):
        raise ValueError(
            "translation output directory must not overlap the reserved version-diff report tree"
        )


def _absolute_without_resolving_links(path: Path) -> Path:
    return Path(os.path.abspath(path))


def _paths_overlap(first: Path, second: Path) -> bool:
    return first == second or first in second.parents or second in first.parents


def _resolved_version_diff_paths(version_diff_dir: Path) -> set[Path]:
    protected: set[Path] = set()
    try:
        protected.add(version_diff_dir.resolve())
    except (OSError, RuntimeError):
        pass
    try:
        exists_or_link = (
            version_diff_dir.exists()
            or version_diff_dir.is_symlink()
            or _is_junction(version_diff_dir)
        )
    except (OSError, RuntimeError):
        return protected
    if not exists_or_link:
        return protected

    try:
        for directory in version_diff_dir.iterdir():
            from_version, separator, to_version = directory.name.rpartition("-to-")
            if not separator or not from_version or not to_version:
                continue
            try:
                protected.add(directory.resolve())
            except (OSError, RuntimeError):
                pass
            report_path = directory / "key-changes.json"
            try:
                report_exists_or_link = (
                    report_path.exists()
                    or report_path.is_symlink()
                    or _is_junction(report_path)
                )
            except (OSError, RuntimeError):
                continue
            if not report_exists_or_link:
                continue
            try:
                resolved_report = report_path.resolve()
            except (OSError, RuntimeError):
                continue
            protected.add(resolved_report)
            protected.add(resolved_report.parent)
    except (OSError, RuntimeError):
        pass
    return protected


def _is_junction(path: Path) -> bool:
    is_junction = getattr(path, "is_junction", None)
    return bool(is_junction is not None and is_junction())


def _safe_translation_workspace(root: Path, language: str, output_dir: Path) -> Path:
    workspace = root.resolve()
    base = (root / "reports" / "translation").resolve()
    default = (base / language).resolve()
    target = output_dir.resolve()
    if target == workspace or workspace not in target.parents:
        raise ValueError("translation workspace cleanup target must be inside the project workspace")
    if target == base:
        raise ValueError("translation workspace cleanup cannot remove reports/translation itself")
    if target == default or base in target.parents:
        return target
    if not target.exists() or (target / "plan.json").exists():
        return target
    raise ValueError("custom translation workspace cleanup requires an existing plan.json")


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
