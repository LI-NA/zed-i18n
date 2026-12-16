from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tomllib


GPUI_ACTION_DOCS = "runtime-overlay/gpui_action_docs.txt"


def manifest_source_path(zed_root: Path, relative: str) -> Path:
    if relative == GPUI_ACTION_DOCS:
        return Path(__file__).parent / "runtime_overlay" / Path(relative).name
    return zed_root / relative


@dataclass(frozen=True)
class ProjectConfig:
    zed_version: str
    zed_repository: str
    cache_dir: Path
    zed_commit: str | None = None
    # zed_ref names the ref to check out, while zed_version stays the release version used
    # for cache paths, package versions, and reports. A fork keeps its own changes on a
    # separate ref so the version string can remain that of the upstream release.
    zed_ref: str | None = None


def load_project_config(root: Path) -> ProjectConfig:
    config_path = root / "config" / "project.toml"
    data = tomllib.loads(config_path.read_text(encoding="utf-8"))
    return ProjectConfig(
        zed_version=data["zed_version"],
        zed_repository=data["zed_repository"],
        cache_dir=Path(data["cache_dir"]),
        zed_commit=data.get("zed_commit"),
        zed_ref=data.get("zed_ref"),
    )


def zed_checkout_path(root: Path, config: ProjectConfig) -> Path:
    return root / config.cache_dir / config.zed_version


def zed_clean_extract_checkout_path(root: Path, config: ProjectConfig) -> Path:
    return root / config.cache_dir / f"{config.zed_version}-clean-extract"
