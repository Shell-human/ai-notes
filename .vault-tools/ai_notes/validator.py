"""Comprehensive vault validator (links, frontmatter, titles, hygiene)."""

from __future__ import annotations

import time

from .config import REQUIRED_FRONTMATTER_KEYS, VaultConfig
from .indexer import IndexBuildResult, build_index
from .models import IssueSeverity, ValidationIssue, ValidationReport
from .parser import is_valid_iso_date, parse_note_file
from .storage import iter_note_paths


def validate_vault(
    config: VaultConfig,
    *,
    strict: bool = False,
    write_index: bool = True,
) -> tuple[ValidationReport, IndexBuildResult]:
    """Validate every canonical note and rebuild the index."""
    t0 = time.perf_counter()
    issues: list[ValidationIssue] = []

    seen_titles: dict[str, str] = {}
    seen_titles_ci: dict[str, tuple[str, str]] = {}
    seen_aliases: dict[str, str] = {}

    for note_path in iter_note_paths(config):
        rec, had_encoding_error = parse_note_file(config, note_path)

        if had_encoding_error:
            issues.append(
                ValidationIssue(
                    code="INVALID_UTF8",
                    severity=IssueSeverity.ERROR,
                    message=f"non-UTF-8 bytes detected: {rec.path}",
                    path=rec.path,
                )
            )

        if not rec.has_frontmatter:
            issues.append(
                ValidationIssue(
                    code="MISSING_FRONTMATTER",
                    severity=IssueSeverity.ERROR,
                    message=f"missing frontmatter: {rec.path}",
                    path=rec.path,
                )
            )
        else:
            if "title" not in rec.frontmatter_keys or not rec.title.strip():
                issues.append(
                    ValidationIssue(
                        code="MISSING_TITLE",
                        severity=IssueSeverity.ERROR,
                        message=f"missing required frontmatter 'title': {rec.path}",
                        path=rec.path,
                    )
                )
            for required_key in REQUIRED_FRONTMATTER_KEYS:
                if required_key == "title":
                    continue
                if required_key not in rec.frontmatter_keys:
                    issues.append(
                        ValidationIssue(
                            code="MISSING_FRONTMATTER_FIELD",
                            severity=IssueSeverity.ERROR if strict else IssueSeverity.WARNING,
                            message=f"missing recommended frontmatter '{required_key}': {rec.path}",
                            path=rec.path,
                        )
                    )
            if rec.created is not None and not is_valid_iso_date(rec.created):
                issues.append(
                    ValidationIssue(
                        code="INVALID_DATE",
                        severity=IssueSeverity.ERROR,
                        message=f"invalid 'created' date '{rec.created}': {rec.path}",
                        path=rec.path,
                    )
                )
            if rec.updated is not None and not is_valid_iso_date(rec.updated):
                issues.append(
                    ValidationIssue(
                        code="INVALID_DATE",
                        severity=IssueSeverity.ERROR,
                        message=f"invalid 'updated' date '{rec.updated}': {rec.path}",
                        path=rec.path,
                    )
                )

        if rec.title in seen_titles:
            issues.append(
                ValidationIssue(
                    code="DUPLICATE_TITLE",
                    severity=IssueSeverity.ERROR,
                    message=f"duplicate title {rec.title}: {seen_titles[rec.title]} & {rec.path}",
                    path=rec.path,
                    target=seen_titles[rec.title],
                )
            )
        else:
            seen_titles[rec.title] = rec.path
            lower = rec.title.casefold()
            if lower in seen_titles_ci:
                prev_title, prev_path = seen_titles_ci[lower]
                issues.append(
                    ValidationIssue(
                        code="DUPLICATE_TITLE_CASE",
                        severity=IssueSeverity.WARNING if not strict else IssueSeverity.ERROR,
                        message=f"case-colliding title '{rec.title}' vs '{prev_title}': {prev_path} & {rec.path}",
                        path=rec.path,
                        target=prev_path,
                    )
                )
            else:
                seen_titles_ci[lower] = (rec.title, rec.path)

        for alias in rec.aliases:
            if alias in seen_aliases:
                issues.append(
                    ValidationIssue(
                        code="DUPLICATE_ALIAS",
                        severity=IssueSeverity.WARNING if not strict else IssueSeverity.ERROR,
                        message=f"duplicate alias '{alias}': {seen_aliases[alias]} & {rec.path}",
                        path=rec.path,
                        target=seen_aliases[alias],
                    )
                )
            else:
                seen_aliases[alias] = rec.path

        if rec.title in rec.links:
            issues.append(
                ValidationIssue(
                    code="SELF_LINK",
                    severity=IssueSeverity.WARNING,
                    message=f"self-link [[{rec.title}]] in {rec.path}",
                    path=rec.path,
                    target=rec.title,
                )
            )

    index_result = build_index(config, write=write_index)

    title_to_path = {n.title: n.path for n in index_result.notes}
    for broken in index_result.broken_links:
        issues.append(
            ValidationIssue(
                code="BROKEN_LINK",
                severity=IssueSeverity.ERROR,
                message=f"broken link [[{broken.target}]] in {broken.source}",
                path=title_to_path.get(broken.source),
                target=broken.target,
            )
        )

    for folder, count in index_result.folders.items():
        if folder and count > config.shard_threshold:
            issues.append(
                ValidationIssue(
                    code="FOLDER_SHARD_RECOMMENDED",
                    severity=IssueSeverity.WARNING,
                    message=f"folder '{folder}' has {count} notes (threshold {config.shard_threshold}); consider sharding by year",
                    path=folder,
                )
            )

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    report = ValidationReport(
        issues=tuple(issues),
        note_count=len(index_result.notes),
        edge_count=len(index_result.edges),
        broken_link_count=len(index_result.broken_links),
        elapsed_ms=elapsed_ms,
    )
    return report, index_result
