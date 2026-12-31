from __future__ import annotations

import argparse
from collections import deque
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import time
import tomllib
from typing import Iterable, Mapping
import zipfile
import zlib

from .apply import apply_translations
from .apply_universal import apply_universal
from .config import load_project_config, zed_checkout_path
from .deb import build_release_debs, deb_asset_name
from .distribution import (
    DistributionConfig,
    apply_distribution_patches,
    distribution_build_env,
    load_distribution_config,
    parse_i18n_revision,
    patch_macos_bundle_localizations,
    resolve_update_manifest_url,
)
from .runtime_bundles import generate_runtime_bundles, load_locale_config, release_locale_ids
from .zed_source import ensure_inside_workspace


DEFAULT_UPDATE_EXPLANATION = (
    "Install localized Zed updates from the zed-i18n GitHub Releases page."
)

# "universal" ships one build per platform/arch with every locale bundled at
# runtime; "per-language" is the legacy rollback path that bakes one locale
# into each build.
BUILD_MODES = ("universal", "per-language")


def validate_build_mode(mode: str) -> str:
    if mode not in BUILD_MODES:
        raise ValueError(f"unknown build mode: {mode}; available: {', '.join(BUILD_MODES)}")
    return mode


@dataclass(frozen=True)
class BuildPlatform:
    id: str
    platform: str
    arch: str
    runner: str
    bundle_target: str


@dataclass(frozen=True)
class DiskSummaryEntry:
    label: str
    path: Path
    total_bytes: int
    used_bytes: int
    free_bytes: int


BUILD_PLATFORMS: tuple[BuildPlatform, ...] = (
    BuildPlatform("linux-x86_64", "linux", "x86_64", "ubuntu-24.04", ""),
    BuildPlatform("linux-aarch64", "linux", "aarch64", "ubuntu-24.04-arm", ""),
    BuildPlatform("macos-x86_64", "macos", "x86_64", "macos-15-intel", "x86_64-apple-darwin"),
    BuildPlatform("macos-aarch64", "macos", "aarch64", "macos-15", "aarch64-apple-darwin"),
    BuildPlatform("windows-x86_64", "windows", "x86_64", "windows-2022", ""),
    BuildPlatform("windows-aarch64", "windows", "aarch64", "windows-2022", ""),
)

PLATFORM_BY_ID = {platform.id: platform for platform in BUILD_PLATFORMS}

SIGNING_ENV_VARS = {
    "AZURE_TENANT_ID",
    "AZURE_CLIENT_ID",
    "AZURE_CLIENT_SECRET",
    "ACCOUNT_NAME",
    "CERT_PROFILE_NAME",
    "ENDPOINT",
    "FILE_DIGEST",
    "TIMESTAMP_DIGEST",
    "TIMESTAMP_SERVER",
}

# Intentionally empty: full bundle-mac retries can rerun license generation and Rust builds.
# Retry known transient macOS packaging failures inside the patched Zed script instead.
MACOS_TRANSIENT_BUNDLE_ERRORS: tuple[str, ...] = ()
STREAMED_COMMAND_TAIL_LINES = 1000


def windows_signing_env_complete(env: Mapping[str, str]) -> bool:
    return all(env.get(name) for name in SIGNING_ENV_VARS)


def runner_override_env_name(platform_id: str) -> str:
    return f"ZED_I18N_RUNNER_{platform_id.upper().replace('-', '_')}"


def runner_label(platform: BuildPlatform) -> str | list[str]:
    value = os.environ.get(runner_override_env_name(platform.id), "").strip()
    if not value:
        return platform.runner
    if value.startswith("["):
        labels = json.loads(value)
        if not isinstance(labels, list) or not all(isinstance(label, str) for label in labels):
            raise ValueError(f"invalid runner label list for {platform.id}: {value}")
        return labels
    return value


def list_translation_languages(root: Path) -> list[str]:
    # config/locales.toml is authoritative; translations/*.json stems would
    # also pick up model-scoped artifacts like ko-KR.<model>.json.
    locales = release_locale_ids(root)
    missing = [
        locale
        for locale in locales
        if not (root / "translations" / f"{locale}.json").is_file()
    ]
    if missing:
        raise ValueError(
            "enabled locales are missing final translation files: " + ", ".join(missing)
        )
    return locales


def split_csv(value: str | None) -> list[str]:
    if value is None:
        return []
    normalized = value.replace("\n", ",").replace(" ", ",")
    return [item.strip() for item in normalized.split(",") if item.strip()]


def select_languages(root: Path, language_spec: str | None) -> list[str]:
    available = list_translation_languages(root)
    if not language_spec or language_spec.lower() == "all":
        return available

    requested = split_csv(language_spec)
    missing = [language for language in requested if language not in available]
    if missing:
        raise ValueError(
            "unknown language(s): "
            + ", ".join(missing)
            + "; available: "
            + ", ".join(available)
        )
    return requested


def select_platforms(platform_spec: str | None) -> list[BuildPlatform]:
    if not platform_spec or platform_spec.lower() == "all":
        return list(BUILD_PLATFORMS)

    selected: list[BuildPlatform] = []
    seen: set[str] = set()
    aliases = {"mac": "macos"}
    by_family: dict[str, list[BuildPlatform]] = {}
    for platform in BUILD_PLATFORMS:
        by_family.setdefault(platform.platform, []).append(platform)

    for item in split_csv(platform_spec):
        item = aliases.get(item, item)
        if item in PLATFORM_BY_ID:
            candidates = [PLATFORM_BY_ID[item]]
        elif item in by_family:
            candidates = by_family[item]
        else:
            raise ValueError(
                f"unknown platform: {item}; available: "
                + ", ".join(platform.id for platform in BUILD_PLATFORMS)
            )

        for candidate in candidates:
            if candidate.id not in seen:
                selected.append(candidate)
                seen.add(candidate.id)

    return selected


def shard_items(items: list[str], shard_size: int) -> list[list[str]]:
    if shard_size <= 0:
        raise ValueError("shard size must be positive")
    return [items[index : index + shard_size] for index in range(0, len(items), shard_size)]


def build_matrix(
    root: Path,
    language_spec: str | None = None,
    platform_spec: str | None = None,
    shard_size: int = 1,
    mode: str = "universal",
) -> tuple[list[str], list[dict[str, object]]]:
    validate_build_mode(mode)
    platforms = select_platforms(platform_spec)

    rows: list[dict[str, object]] = []
    if mode == "universal":
        # A universal build embeds every enabled translation, so the
        # validation job must always cover the full release locale set;
        # the requested language filter is only checked for typos.
        select_languages(root, language_spec)
        languages = select_languages(root, None)
        for platform in platforms:
            rows.append(
                {
                    "id": platform.id,
                    "platform": platform.platform,
                    "arch": platform.arch,
                    "runner": runner_label(platform),
                    "bundle_target": platform.bundle_target,
                    "mode": mode,
                    "languages": "",
                    "artifact": f"zed-i18n-{platform.id}",
                }
            )
        return languages, rows

    languages = select_languages(root, language_spec)
    language_shards = shard_items(languages, shard_size)
    for platform in platforms:
        for shard_index, shard in enumerate(language_shards, start=1):
            shard_name = shard[0] if shard_size == 1 else f"shard-{shard_index}"
            rows.append(
                {
                    "id": f"{platform.id}-{shard_name}",
                    "platform": platform.platform,
                    "arch": platform.arch,
                    "runner": runner_label(platform),
                    "bundle_target": platform.bundle_target,
                    "mode": mode,
                    "languages": ",".join(shard),
                    "artifact": f"zed-i18n-{platform.id}-{shard_name}",
                }
            )
    return languages, rows


def write_github_matrix_outputs(
    root: Path,
    language_spec: str | None,
    platform_spec: str | None,
    shard_size: int,
    mode: str = "universal",
) -> None:
    outputs = github_matrix_outputs(root, language_spec, platform_spec, shard_size, mode)
    for name, value in outputs.items():
        print(f"{name}={value}")


def github_matrix_outputs(
    root: Path,
    language_spec: str | None,
    platform_spec: str | None,
    shard_size: int,
    mode: str = "universal",
) -> dict[str, str]:
    config = load_project_config(root)
    languages, rows = build_matrix(root, language_spec, platform_spec, shard_size, mode)
    rows_by_platform = {
        platform: [row for row in rows if row["platform"] == platform]
        for platform in ("linux", "macos", "windows")
    }

    outputs = {
        "matrix": github_matrix_json(rows),
        "languages": ",".join(languages),
        "zed-version": config.zed_version,
        "build-count": str(len(rows)),
    }
    for platform, platform_rows in rows_by_platform.items():
        outputs[f"{platform}-matrix"] = github_matrix_json(platform_rows)
        outputs[f"{platform}-build-count"] = str(len(platform_rows))
    return outputs


def github_matrix_json(rows: list[dict[str, object]]) -> str:
    return json.dumps({"include": rows}, separators=(",", ":"))


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def reset_zed_checkout(zed_root: Path) -> None:
    subprocess.run(["git", "reset", "--hard"], cwd=zed_root, check=True)


def apply_language(root: Path, zed_root: Path, language: str) -> None:
    manifest = read_json(root / "manifest" / "ui-strings.json")
    translations = read_json(root / "translations" / f"{language}.json")
    report = apply_translations(zed_root, manifest, translations)
    write_json(root / "reports" / f"apply-{language}.json", asdict(report))
    if not report.ok:
        raise RuntimeError(
            f"apply failed for {language}: "
            f"{len(report.missing)} missing translations, {len(report.stale)} stale occurrences"
        )
    print(f"Applied {len(report.applied)} source strings for {language}")


def zed_crate_version(zed_root: Path) -> str:
    cargo_toml = zed_root / "crates" / "zed" / "Cargo.toml"
    data = tomllib.loads(cargo_toml.read_text(encoding="utf-8"))
    return data["package"]["version"]


def bundle_env(
    zed_root: Path,
    platform: str,
    distribution: DistributionConfig | None = None,
    language: str | None = None,
    release_tag: str | None = None,
    repository: str | None = None,
    universal: bool = False,
) -> dict[str, str]:
    env = os.environ.copy()
    env.setdefault("CARGO_INCREMENTAL", "0")
    if distribution is None:
        env.setdefault("ZED_UPDATE_EXPLANATION", DEFAULT_UPDATE_EXPLANATION)
    elif language or universal:
        env = distribution_build_env(
            distribution,
            env,
            locale=language,
            release_tag=release_tag,
            repository=repository,
        )
    env.setdefault("RELEASE_VERSION", zed_crate_version(zed_root))
    if platform == "linux":
        env.setdefault("CC", "clang-18")
        env.setdefault("CXX", "clang++-18")
    if platform == "windows" and not windows_signing_env_complete(env):
        env.pop("CI", None)
        print("Windows signing variables are incomplete; building unsigned installer.")
    return env


def bundle_command(platform: str, arch: str, bundle_target: str) -> list[str]:
    if platform == "linux":
        return ["bash", "./script/bundle-linux"]
    if platform == "macos":
        return ["bash", "./script/bundle-mac", bundle_target]
    if platform == "windows":
        return [
            "pwsh",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            "script/bundle-windows.ps1",
            "-Architecture",
            arch,
        ]
    raise ValueError(f"unsupported platform: {platform}")


def prepare_windows_bundle_script(zed_root: Path) -> None:
    default_path = (
        r"C:\Program Files\Microsoft Visual Studio\2022\Community"
        r"\Common7\Tools\Launch-VsDevShell.ps1"
    )
    if Path(default_path).exists():
        return

    for edition in ["Enterprise", "Professional", "BuildTools"]:
        candidate = (
            Path(r"C:\Program Files\Microsoft Visual Studio\2022")
            / edition
            / "Common7"
            / "Tools"
            / "Launch-VsDevShell.ps1"
        )
        if candidate.exists():
            script_path = zed_root / "script" / "bundle-windows.ps1"
            script = script_path.read_text(encoding="utf-8")
            script_path.write_text(
                script.replace(default_path, str(candidate)),
                encoding="utf-8",
            )
            print(f"Using Visual Studio developer shell: {candidate}")
            return


def patch_remote_server_build(zed_root: Path, platform: str) -> None:
    if platform == "linux":
        bundle_linux = zed_root / "script" / "bundle-linux"
        patch_linux_remote_server_build(bundle_linux)
        patch_linux_archive_integrity(bundle_linux)
    elif platform == "macos":
        bundle_macos = zed_root / "script" / "bundle-mac"
        patch_macos_remote_server_build(bundle_macos)
        patch_macos_bundle_transient_retries(bundle_macos)
    elif platform == "windows":
        patch_windows_remote_server_build(zed_root / "script" / "bundle-windows.ps1")
    else:
        raise ValueError(f"unsupported platform: {platform}")


def patch_linux_remote_server_build(path: Path) -> None:
    script = path.read_text(encoding="utf-8")
    script = re.sub(
        r"^musl_triple=\$\{target_triple%-gnu\}-musl\r?\n"
        r'^remote_server_triple=\$\{REMOTE_SERVER_TARGET:-"\$\{musl_triple\}"\}\r?\n'
        r"rustup_installed=false\r?\n"
        r"if command -v rustup >/dev/null 2>&1; then\r?\n"
        r"[ \t]+rustup_installed=true\r?\n"
        r"fi\r?\n\r?\n?",
        "",
        script,
        flags=re.MULTILINE,
    )
    script = re.sub(
        r'^if "\$rustup_installed"; then\r?\n'
        r'[ \t]+rustup target add "\$remote_server_triple"\r?\n'
        r"fi\r?\n\r?\n?",
        "",
        script,
        flags=re.MULTILINE,
    )
    script = re.sub(
        r"^# Build remote_server in separate invocation to prevent feature unification from other crates\r?\n"
        r".*?^cargo [^\r\n]*--package remote_server[^\r\n]*\r?\n\r?\n?",
        "",
        script,
        flags=re.MULTILINE | re.DOTALL,
    )
    script = re.sub(
        r' \\\n[ \t]+"\$\{target_dir\}/\$\{remote_server_triple\}"/release/remote-server(?=; then|$)',
        "",
        script,
        flags=re.MULTILINE,
    )
    script = re.sub(
        r"\n# Ensure that remote_server does not depend on libssl nor libcrypto, as we got rid of these deps\.\n"
        r"if ldd \"\$\{target_dir\}/\$\{remote_server_triple\}/release/remote-server\" \| grep -q 'libcrypto\\\|libssl'; then\n"
        r"    if \[\[ \"\$remote_server_triple\" == \*-musl \]\]; then\n"
        r"        echo \"Error: remote_server still depends on libssl or libcrypto\" && exit 1\n"
        r"    else\n"
        r"        echo \"Info: Using non-musl remote-server build\.\"\n"
        r"    fi\n"
        r"fi\n",
        "\n",
        script,
    )
    script = re.sub(
        r'^gzip -f --stdout --best "\$\{temp_dir\}/remote_server" > "\$\{target_dir\}/zed-remote-server-linux-\$\{arch\}\.gz"\r?\n',
        "",
        script,
        flags=re.MULTILINE,
    )
    script = "".join(
        line
        for line in script.splitlines(keepends=True)
        if "--package remote_server" not in line
        and "zed-remote-server-linux" not in line
        and not ("llvm-objcopy " in line and "/remote-server" in line)
    )
    if "remote_server" in script or "remote-server" in script:
        remaining = [
            line.strip() for line in script.splitlines()
            if "remote_server" in line or "remote-server" in line
        ]
        raise ValueError(f"failed to remove Linux remote_server build steps: {remaining}")
    path.write_text(script, encoding="utf-8")


def patch_linux_archive_integrity(path: Path) -> None:
    # The stripped staging tree is deleted by the script's EXIT trap. Use GNU
    # tar's byte comparison while it is still available, without unpacking to disk.
    script = path.read_text(encoding="utf-8")
    create = 'tar -czvf "${target_dir}/release/$archive" -C ${temp_dir} "zed$suffix.app"'
    compare = r'''for binary in "$zed_dir/libexec/zed-editor" "$zed_dir/bin/zed"; do
    if [[ ! -s "$binary" || ! -x "$binary" ]]; then
        echo "Missing, empty or non-executable Linux binary: $binary" >&2
        exit 1
    fi
done
(cd "$temp_dir" && find "zed$suffix.app" -print0) |
    tar --compare -zf "${target_dir}/release/$archive" -C "$temp_dir" --no-recursion --null -T -'''
    if script.count(create) != 1:
        raise ValueError(f"expected one Linux tar creation target in {path}")
    if compare not in script:
        path.write_text(script.replace(create, create + "\n" + compare), encoding="utf-8")


def patch_macos_remote_server_build(path: Path) -> None:
    script = path.read_text(encoding="utf-8")
    script = re.sub(
        r'^[ \t]*remote_server_features="[^"\r\n]*"\r?\n',
        "",
        script,
        flags=re.MULTILINE,
    )
    script = re.sub(
        r"^# Build remote_server in separate invocation to prevent feature unification from other crates\r?\n"
        r".*?^cargo [^\r\n]*--package remote_server[^\r\n]*\r?\n\r?\n?",
        "",
        script,
        flags=re.MULTILINE | re.DOTALL,
    )
    script = re.sub(
        r'\n[ \t]+if ! dsymutil --flat "target/\$\{target_triple\}/\$\{target_dir\}/remote-server" 2> target/dsymutil\.log; then\r?\n'
        r"[ \t]+echo \"dsymutil failed\"\r?\n"
        r"[ \t]+cat target/dsymutil\.log\r?\n"
        r"[ \t]+exit 1\r?\n"
        r"[ \t]+fi\r?\n",
        "\n",
        script,
    )
    script = script.replace(
        ' \\\n                "target/${target_triple}/${target_dir}/remote-server.dwarf"',
        "",
    )
    script = re.sub(
        r'^sign_binary "target/\$target_triple/release/remote-server"\r?\n',
        "",
        script,
        flags=re.MULTILINE,
    )
    script = re.sub(
        r"^gzip -f --stdout --best target/\$target_triple/release/remote-server > target/zed-remote-server-macos-\$arch_suffix\.gz\r?\n",
        "",
        script,
        flags=re.MULTILINE,
    )
    script = "".join(
        line
        for line in script.splitlines(keepends=True)
        if "--package remote_server" not in line
        and "zed-remote-server-macos" not in line
        and not (line.lstrip().startswith("strip ") and "/remote-server" in line)
    )
    if "remote_server" in script or "remote-server" in script:
        remaining = [
            line.strip() for line in script.splitlines()
            if "remote_server" in line or "remote-server" in line
        ]
        raise ValueError(f"failed to remove macOS remote_server build steps: {remaining}")
    path.write_text(script, encoding="utf-8")


MACOS_GIT_DOWNLOAD_RETRY_FUNCTION = r'''
function download_and_unpack() {
    local url=$1
    local expected_sha256=$2
    local path_to_unpack=$3
    local target_path=$4
    local temp_dir=""
    local archive actual_sha256 attempt
    local rc=0

    if ! command -v curl &> /dev/null; then
        echo "curl is not installed. Please install curl to continue."
        exit 1
    fi

    for attempt in 1 2 3; do
        temp_dir=$(mktemp -d) || return $?
        archive="$temp_dir/archive.tar.gz"
        rc=0
        curl --silent --fail --location --output "$archive" "$url" || rc=$?
        if [[ "$rc" -eq 0 ]]; then
            if ! actual_sha256=$(shasum --algorithm 256 "$archive" | cut -d ' ' -f 1) ||
                [[ "$actual_sha256" != "$expected_sha256" ]]; then
                echo "SHA-256 mismatch for $url: expected $expected_sha256, got $actual_sha256" >&2
                rm -rf "$temp_dir"
                return 1
            fi
            tar -xvz -C "$temp_dir" -f "$archive" "$path_to_unpack" || rc=$?
        fi
        if [[ "$rc" -eq 0 ]]; then
            mv "$temp_dir/$path_to_unpack" "$target_path" || rc=$?
            rm -rf "$temp_dir"
            return "$rc"
        fi
        rm -rf "$temp_dir"
        if [[ "$attempt" = "3" ]]; then
            return "$rc"
        fi
        echo "Retrying git binary download after failed unpack attempt $attempt"
        sleep 5
    done
}
'''.lstrip()


MACOS_GIT_DOWNLOAD_FUNCTION = r'''
function download_git() {
    local architecture=$1
    local target_binary=$2
    local tmp_dir=""
    local rc=0

    tmp_dir=$(mktemp -d)
    pushd "$tmp_dir"

    case "$architecture" in
        aarch64-apple-darwin)
            download_and_unpack "https://github.com/desktop/dugite-native/releases/download/${GIT_VERSION}/dugite-native-${GIT_VERSION}-${GIT_VERSION_SHA}-macOS-arm64.tar.gz" "$GIT_ARM64_SHA256" bin/git ./git || rc=$?
            ;;
        x86_64-apple-darwin)
            download_and_unpack "https://github.com/desktop/dugite-native/releases/download/${GIT_VERSION}/dugite-native-${GIT_VERSION}-${GIT_VERSION_SHA}-macOS-x64.tar.gz" "$GIT_X64_SHA256" bin/git ./git || rc=$?
            ;;
        *)
            echo "Unsupported architecture: $architecture"
            rc=1
            ;;
    esac

    popd

    if [[ "$rc" -ne 0 ]]; then
        rm -rf "$tmp_dir"
        return "$rc"
    fi

    if mv "${tmp_dir}/git" "${target_binary}"; then
        rm -rf "$tmp_dir"
        return 0
    else
        rc=$?
        rm -rf "$tmp_dir"
        return "$rc"
    fi
}
'''.lstrip()


MACOS_DMG_RETRY_HELPER = r'''
function cleanup_dmg_create_retry_state() {
    local source_directory=$1
    local file_path=$2
    local absolute_file_path=""
    local hdiutil_info=""

    absolute_file_path="$(cd "$(dirname "$file_path")" && pwd)/$(basename "$file_path")"
    hdiutil_info="$(hdiutil info 2>&1 || true)"
    printf "%s\n" "$hdiutil_info"
    printf "%s\n" "$hdiutil_info" | awk -v target="$absolute_file_path" '
        $0 ~ /^image-path[[:space:]]*:/ {
            image_path=$0
            sub(/^image-path[[:space:]]*:[[:space:]]*/, "", image_path)
            in_target=(image_path == target)
            next
        }
        in_target && $1 ~ /^\/dev\/disk/ {
            print $1
        }
        $0 ~ /^=+/ {
            in_target=0
        }
    ' | while read -r device; do
        hdiutil detach "$device" -force || true
    done

    rm -f "${source_directory}/Applications" || true
    rm -f "$file_path" || true
}

verify_dmg_payload() (
    # Scope the EXIT trap to this mount. The caller may already have a keychain trap.
    local file_path=$1 bundle_name=$2 expected=$3 mount_dir
    mount_dir=$(mktemp -d) || exit 1
    trap 'rmdir "$mount_dir" 2>/dev/null || true' EXIT
    # The packaged image includes a license prompt. Never let it read CI stdin.
    hdiutil attach -readonly -nobrowse -noautoopen -mountpoint "$mount_dir" "$file_path" <<< Y || exit 1
    trap 'hdiutil detach "$mount_dir" || hdiutil detach "$mount_dir" -force || exit 1
          rmdir "$mount_dir" 2>/dev/null || true' EXIT
    local app="$mount_dir/$bundle_name"
    (cd "$app/Contents/MacOS" && shasum -a 256 --check <<< "$expected") || exit 1
    codesign --verify --deep --strict --verbose=2 "$app" || exit 1
    echo "Verified DMG payload and code signature: $file_path"
)

function create_dmg_with_retry() {
    local source_directory=$1
    local file_path=$2
    local bundle_name=$3 expected=$4
    local create_output=""
    local rc=0

    for attempt in 1 2 3; do
        rm -f "${source_directory}/Applications" || true
        rm -f "$file_path" || true
        ln -s /Applications "${source_directory}/Applications"

        if create_output="$(hdiutil create -volname Zed -srcfolder "${source_directory}" -ov -format UDZO "${file_path}" 2>&1)"; then
            printf "%s\n" "$create_output"
            rm -f "${source_directory}/Applications"
            echo "Adding license agreement to DMG"
            if dmg-license script/terms/terms.json "$file_path" &&
                verify_dmg_payload "$file_path" "$bundle_name" "$expected"; then
                return 0
            else
                rc=$?
            fi
        else
            rc=$?
            printf "%s\n" "$create_output" >&2
        fi

        echo "DMG packaging or integrity check failed (attempt $attempt of 3)" >&2
        cleanup_dmg_create_retry_state "$source_directory" "$file_path"
        if [[ "$attempt" = "3" ]]; then
            return "$rc"
        fi

        sleep 10
        echo "Retrying hdiutil create after cleanup (attempt $((attempt + 1)) of 3)"
    done
}
'''.lstrip()


def patch_macos_git_download_transient_retries(path: Path) -> None:
    script = path.read_text(encoding="utf-8")

    original_unpack = r'''
function download_and_unpack() {
    local url=$1
    local expected_sha256=$2
    local path_to_unpack=$3
    local target_path=$4

    temp_dir=$(mktemp -d)

    if ! command -v curl &> /dev/null; then
        echo "curl is not installed. Please install curl to continue."
        exit 1
    fi

    local archive="$temp_dir/archive.tar.gz"
    curl --silent --fail --location --output "$archive" "$url"

    local actual_sha256
    actual_sha256=$(shasum --algorithm 256 "$archive" | cut -d ' ' -f 1)
    if [[ "$actual_sha256" != "$expected_sha256" ]]; then
        echo "SHA-256 mismatch for $url: expected $expected_sha256, got $actual_sha256"
        rm -rf "$temp_dir"
        exit 1
    fi

    tar -xvz -C "$temp_dir" -f "$archive" $path_to_unpack

    mv "$temp_dir/$path_to_unpack" "$target_path"

    rm -rf "$temp_dir"
}
'''.lstrip()
    if MACOS_GIT_DOWNLOAD_RETRY_FUNCTION not in script:
        if script.count(original_unpack) != 1:
            raise ValueError(f"expected one download_and_unpack target in {path}")
        script = script.replace(original_unpack, MACOS_GIT_DOWNLOAD_RETRY_FUNCTION, 1)

    original_download_git = r'''
function download_git() {
    local architecture=$1
    local target_binary=$2

    tmp_dir=$(mktemp -d)
    pushd "$tmp_dir"

    case "$architecture" in
        aarch64-apple-darwin)
            download_and_unpack "https://github.com/desktop/dugite-native/releases/download/${GIT_VERSION}/dugite-native-${GIT_VERSION}-${GIT_VERSION_SHA}-macOS-arm64.tar.gz" "$GIT_ARM64_SHA256" bin/git ./git
            ;;
        x86_64-apple-darwin)
            download_and_unpack "https://github.com/desktop/dugite-native/releases/download/${GIT_VERSION}/dugite-native-${GIT_VERSION}-${GIT_VERSION_SHA}-macOS-x64.tar.gz" "$GIT_X64_SHA256" bin/git ./git
            ;;
        *)
            echo "Unsupported architecture: $architecture"
            exit 1
            ;;
    esac

    popd

    mv "${tmp_dir}/git" "${target_binary}"
    rm -rf "$tmp_dir"
}
'''.lstrip()
    if MACOS_GIT_DOWNLOAD_FUNCTION not in script:
        if script.count(original_download_git) != 1:
            raise ValueError(f"expected one download_git target in {path}")
        script = script.replace(original_download_git, MACOS_GIT_DOWNLOAD_FUNCTION, 1)

    path.write_text(script, encoding="utf-8")


def patch_macos_dmg_create_transient_retries(path: Path) -> None:
    script = path.read_text(encoding="utf-8")
    retry_call = (
        'create_dmg_with_retry "${dmg_source_directory}" "${dmg_file_path}" '
        '"$bundle_name" "$expected_hashes"'
    )
    if "function create_dmg_with_retry()" in script:
        if retry_call not in script:
            raise ValueError(f"macOS DMG retry helper exists without call site in {path}")
        return

    helper_anchor = "function sign_app_binaries() {\n"
    if script.count(helper_anchor) != 1:
        raise ValueError(f"expected one sign_app_binaries function target in {path}")
    script = script.replace(helper_anchor, MACOS_DMG_RETRY_HELPER + "\n" + helper_anchor, 1)

    hdiutil_call = (
        '        hdiutil create -volname Zed -srcfolder "${dmg_source_directory}" '
        '-ov -format UDZO "${dmg_file_path}"'
    )
    if script.count(hdiutil_call) != 1:
        raise ValueError(f"expected one hdiutil create target in {path}")
    # Capture the signed originals once. Retrying a bad source cannot repair it.
    # Only image creation, license injection and the mounted check are retried.
    license_call = '        dmg-license script/terms/terms.json "${dmg_file_path}"'
    install = "        npm install --global dmg-license minimist"
    staple = '            "${xcode_bin_dir_path}/stapler" staple "${dmg_file_path}"'
    if any(script.count(line) != 1 for line in (license_call, install, staple)):
        raise ValueError(f"expected macOS DMG license and stapler targets in {path}")
    start = script.index(hdiutil_call)
    end = script.index(license_call) + len(license_call)
    commands = [
        line.strip() for line in script[start:end].splitlines()
        if line.strip() and not line.lstrip().startswith(("#", "echo "))
    ]
    if commands != [
        hdiutil_call.strip(),
        'rm ${dmg_source_directory}/Applications',
        install.strip(),
        license_call.strip(),
    ] or end >= script.index(staple):
        raise ValueError(f"unexpected macOS DMG packaging order in {path}")
    preflight = r'''        local original_app="${dmg_source_directory}/$bundle_name" expected_hashes
        codesign --verify --deep --strict --verbose=2 "$original_app"
        expected_hashes=$(cd "$original_app/Contents/MacOS" && shasum -a 256 zed cli git)
'''
    script = script[:start] + preflight + install + "\n        " + retry_call + script[end:]
    # Signing and notarization are expensive and have external side effects.
    # Verify the stapled image again without repeating the submission.
    script = script.replace(
        staple,
        staple + '\n            verify_dmg_payload "$dmg_file_path" "$bundle_name" "$expected_hashes"',
        1,
    )
    path.write_text(script, encoding="utf-8")


def patch_macos_bundle_transient_retries(path: Path) -> None:
    patch_macos_git_download_transient_retries(path)
    patch_macos_dmg_create_transient_retries(path)


def patch_windows_remote_server_build(path: Path) -> None:
    script = path.read_text(encoding="utf-8")
    script = script.replace(
        """function BuildRemoteServer {
    Write-Output "Building remote_server for $target"
    cargo --config .cargo/bundle-config.toml build --release --package remote_server --target $target

    # SSH clients expect remote_server.exe inside the archive.
    Copy-Item -Path ".\\$CargoOutDir\\remote-server.exe" -Destination "$innoDir\\remote_server.exe" -Force
    $remoteServerSrc = (Resolve-Path "$innoDir\\remote_server.exe").Path

    if ($canCodeSign) {
        Write-Output "Code signing remote_server.exe"
        & "$innoDir\\sign.ps1" $remoteServerSrc
    }

    $remoteServerDst = "$env:ZED_WORKSPACE\\target\\zed-remote-server-windows-$Architecture.zip"
    Write-Output "Compressing remote_server to $remoteServerDst"
    Compress-Archive -Path $remoteServerSrc -DestinationPath $remoteServerDst -Force
    Remove-Item -Path $remoteServerSrc -Force

    Write-Output "Remote server compressed successfully"
}

""",
        "",
    )
    script = re.sub(r"^\s*BuildRemoteServer\s*\r?\n", "", script, flags=re.MULTILINE)
    script = re.sub(
        r',\r?\n\s*"\.\\\$CargoOutDir\\remote_server\.pdb"(?=\r?\n\s*\))',
        "",
        script,
    )
    if any(token in script for token in ("BuildRemoteServer", "remote_server", "remote-server")):
        raise ValueError("failed to remove Windows remote_server build steps")
    path.write_text(script, encoding="utf-8")


def app_source_path(
    zed_root: Path,
    platform: str,
    arch: str,
    distribution: DistributionConfig | None = None,
) -> Path:
    target_dir = cargo_target_dir(zed_root)
    if platform == "linux":
        return target_dir / "release" / f"zed-linux-{arch}.tar.gz"
    if platform == "macos":
        return zed_root / "target" / f"{arch}-apple-darwin" / "release" / f"Zed-{arch}.dmg"
    if platform == "windows":
        if distribution is not None:
            return zed_root / "target" / f"{distribution.windows_setup_name}-{arch}.exe"
        return zed_root / "target" / f"Zed-{arch}.exe"
    raise ValueError(f"unsupported platform: {platform}")


def windows_portable_source_path(
    zed_root: Path,
    arch: str,
    distribution: DistributionConfig | None = None,
) -> Path:
    setup_name = distribution.windows_setup_name if distribution is not None else "Zed"
    return zed_root / "target" / f"{setup_name}-{arch}.zip"


def app_asset_name(language: str | None, platform: str, arch: str) -> str:
    # Universal assets (language=None) drop the locale segment entirely.
    locale_segment = f"-{language}" if language else ""
    if platform == "linux":
        return f"zed-i18n{locale_segment}-linux-{arch}.tar.gz"
    if platform == "macos":
        return f"Zed-i18n{locale_segment}-macos-{arch}.dmg"
    if platform == "windows":
        return f"Zed-i18n{locale_segment}-windows-{arch}.exe"
    raise ValueError(f"unsupported platform: {platform}")


def windows_portable_asset_name(language: str | None, arch: str) -> str:
    locale_segment = f"-{language}" if language else ""
    return f"Zed-i18n{locale_segment}-windows-{arch}.zip"


def app_asset_names(language: str | None, platform: str, arch: str) -> list[str]:
    names = [app_asset_name(language, platform, arch)]
    if platform == "linux":
        names.append(deb_asset_name(language, arch))
    if platform == "windows":
        names.append(windows_portable_asset_name(language, arch))
    return names


def expected_app_asset_names(
    languages: Iterable[str],
    platforms: Iterable[BuildPlatform],
) -> list[str]:
    return sorted(
        name
        for platform in platforms
        for language in languages
        for name in app_asset_names(language, platform.platform, platform.arch)
    )


def expected_universal_asset_names(platforms: Iterable[BuildPlatform]) -> list[str]:
    return sorted(
        name
        for platform in platforms
        for name in app_asset_names(None, platform.platform, platform.arch)
    )


WINDOWS_PORTABLE_ENTRIES = (
    "Zed.exe",
    "bin",
    "tools",
    "appx",
    "x64",
    "arm64",
    "conpty.dll",
)
WINDOWS_PORTABLE_COMMON_REQUIRED_ENTRIES = (
    "Zed.exe",
    "bin/zed.exe",
    "bin/zed",
    "tools/auto_update_helper.exe",
    "appx/Zed.appx",
    "appx/Logo.png",
    "appx/explorer_command.dll",
    "conpty.dll",
)
WINDOWS_PORTABLE_ARCH_REQUIRED_ENTRIES = {
    "x86_64": ("x64/OpenConsole.exe", "arm64/OpenConsole.exe"),
    "aarch64": ("arm64/OpenConsole.exe",),
}


def windows_portable_required_entries(arch: str) -> tuple[str, ...]:
    if arch not in WINDOWS_PORTABLE_ARCH_REQUIRED_ENTRIES:
        raise ValueError(f"unsupported Windows architecture: {arch}")
    return (
        *WINDOWS_PORTABLE_COMMON_REQUIRED_ENTRIES,
        *WINDOWS_PORTABLE_ARCH_REQUIRED_ENTRIES[arch],
    )


def verify_windows_installer(installer: Path, payload_dir: Path, arch: str) -> None:
    """Check the Inno Setup 6 loader and the solid LZMA stream without installing."""
    # Inno Setup Shared.Struct.pas, TSetupLdrOffsetTable v2. TotalSize excludes
    # the optional Authenticode signature appended after compilation.
    marker = b"rDlPtS\xcd\xe6\xd7\x7b\x0b\x2a"
    with installer.open("rb") as handle:
        header = handle.read(4 * 1024 * 1024)
        pos = header.find(marker)
        if not header.startswith(b"MZ") or pos < 0 or pos + 64 > len(header):
            raise ValueError(f"missing Inno Setup loader in {installer}")
        version, size, exe, _, _, metadata, data, _, crc = struct.unpack_from(
            "<IQQIIQQII", header, pos + len(marker)
        )
        if (
            version != 2
            or crc != zlib.crc32(header[pos:pos + 60])
            or not pos + 64 <= data < metadata < exe < size <= installer.stat().st_size
            or metadata - data <= 9
        ):
            raise ValueError(f"invalid or truncated Inno Setup loader in {installer}")
        handle.seek(metadata)
        if handle.read(21) != b"Inno Setup Setup Data":
            raise ValueError(f"invalid Inno Setup metadata in {installer}")
        handle.seek(data)
        if handle.read(4) != b"zlb\x1a":
            raise ValueError(f"missing Inno Setup payload in {installer}")
        # zed.iss uses Compression=lzma, SolidCompression=yes. Inno stores
        # the five LZMA properties but omits the eight-byte uncompressed size.
        decoder = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE, memlimit=128 << 20)
        decoder.decompress(handle.read(5) + b"\xff" * 8)
        unpacked = 0
        while not decoder.eof:
            chunk = b""
            if decoder.needs_input:
                chunk = handle.read(min(256 * 1024, metadata - handle.tell()))
                if not chunk:
                    raise ValueError(f"truncated Inno Setup payload in {installer}")
            unpacked += len(decoder.decompress(chunk, max_length=1024 * 1024))
        # Inno may transform call instructions before compressing executables.
        # Check the stream boundary and the minimum uncompressed byte count.
        required = sum(
            (payload_dir / name).stat().st_size for name in windows_portable_required_entries(arch)
        )
        if decoder.unused_data or handle.tell() != metadata or unpacked < required:
            raise ValueError(f"Inno Setup payload size mismatch in {installer}")
    if windows_signing_env_complete(os.environ):
        subprocess.run(
            [
                "pwsh", "-NoProfile", "-Command",
                "if ((Get-AuthenticodeSignature -LiteralPath $env:ZED_INSTALLER).Status -ne 'Valid') "
                "{ throw 'Invalid installer signature' }",
            ],
            env={**os.environ, "ZED_INSTALLER": str(installer)},
            check=True,
        )


def create_windows_portable_zip(zed_root: Path, arch: str, destination: Path) -> None:
    source_dir = zed_root / "inno" / arch
    if not source_dir.exists():
        raise FileNotFoundError(f"expected Windows bundle payload does not exist: {source_dir}")

    missing = [
        entry
        for entry in windows_portable_required_entries(arch)
        if not (source_dir / entry).is_file() or not (source_dir / entry).stat().st_size
    ]
    if missing:
        raise FileNotFoundError(
            f"Windows bundle payload entries are missing or empty: {', '.join(missing)}"
        )

    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        destination.unlink()

    files = {}
    for entry in WINDOWS_PORTABLE_ENTRIES:
        source = source_dir / entry
        if source.is_dir():
            for path in sorted(item for item in source.rglob("*") if item.is_file()):
                files[path.relative_to(source_dir).as_posix()] = path
        elif source.is_file():
            files[entry] = source

    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, source in files.items():
            archive.write(source, name)

    # Reading to EOF checks the CRC. Also detect valid ZIPs containing wrong bytes.
    with zipfile.ZipFile(destination) as archive:
        if sorted(archive.namelist()) != sorted(files):
            raise ValueError(f"Windows portable ZIP entry mismatch: {destination}")
        for name, source in files.items():
            with archive.open(name) as member:
                if hashlib.file_digest(member, "sha256").hexdigest() != sha256_file(source):
                    raise ValueError(f"Windows portable ZIP SHA-256 mismatch: {name}")

    print(f"Created Windows portable zip {destination}")


def configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8")
        except (OSError, ValueError):
            pass


def run_streaming_command(command: list[str], cwd: Path, env: dict[str, str]) -> None:
    configure_utf8_stdio()
    tail: deque[str] = deque(maxlen=STREAMED_COMMAND_TAIL_LINES)
    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    if process.stdout is not None:
        for line in process.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            tail.append(line)

    return_code = process.wait()
    if return_code != 0:
        raise subprocess.CalledProcessError(return_code, command, output="".join(tail))


def called_process_output(error: subprocess.CalledProcessError) -> str:
    output = error.output if error.output is not None else error.stderr
    if output is None:
        return ""
    if isinstance(output, bytes):
        return output.decode("utf-8", errors="replace")
    return str(output)


def macos_bundle_retry_reason(output: str) -> str | None:
    for pattern in MACOS_TRANSIENT_BUNDLE_ERRORS:
        if pattern in output:
            return pattern
    return None


def macos_arch_suffix(bundle_target: str) -> str:
    if bundle_target == "aarch64-apple-darwin":
        return "aarch64"
    if bundle_target == "x86_64-apple-darwin":
        return "x86_64"
    raise ValueError(f"unsupported macOS bundle target: {bundle_target}")


def cleanup_macos_bundle_retry_state(zed_root: Path, bundle_target: str) -> None:
    # Dormant emergency fallback for future transients that cannot be isolated in bundle-mac.
    arch_suffix = macos_arch_suffix(bundle_target)
    dmg_target_directory = zed_root / "target" / bundle_target / "release"
    dmg_source_directory = dmg_target_directory / "dmg"
    dmg_file_path = dmg_target_directory / f"Zed-{arch_suffix}.dmg"
    app_bundle_directory = dmg_target_directory / "bundle" / "osx"

    print("Cleaning macOS bundle state before retry")
    subprocess.run(["hdiutil", "info"], cwd=zed_root, check=False)
    for volume in (Path("/Volumes/Zed"), Path("/Volumes/Zed 1")):
        if volume.exists():
            subprocess.run(["hdiutil", "detach", str(volume), "-force"], cwd=zed_root, check=False)
    shutil.rmtree(dmg_source_directory, ignore_errors=True)
    shutil.rmtree(app_bundle_directory, ignore_errors=True)
    try:
        dmg_file_path.unlink(missing_ok=True)
    except OSError as error:
        print(f"Warning: failed to remove partial DMG before retry: {error}")


def run_bundle_command_with_retry(
    platform: str,
    bundle_target: str,
    command: list[str],
    zed_root: Path,
    env: dict[str, str],
) -> None:
    try:
        run_streaming_command(command, cwd=zed_root, env=env)
    except subprocess.CalledProcessError as error:
        if platform != "macos":
            raise
        retry_reason = macos_bundle_retry_reason(called_process_output(error))
        if retry_reason is None:
            raise

        # Currently unreachable while MACOS_TRANSIENT_BUNDLE_ERRORS is empty by design.
        print(f"Detected retryable macOS bundle failure: {retry_reason}")
        cleanup_macos_bundle_retry_state(zed_root, bundle_target)
        print("Retrying macOS bundle command once")
        time.sleep(10)
        run_streaming_command(command, cwd=zed_root, env=env)


def cargo_target_dir(zed_root: Path) -> Path:
    target_dir = Path(os.environ.get("CARGO_TARGET_DIR", "target"))
    if not target_dir.is_absolute():
        target_dir = zed_root / target_dir
    return target_dir


def nearest_existing_path(path: Path) -> Path:
    resolved = path.resolve()
    while not resolved.exists():
        parent = resolved.parent
        if parent == resolved:
            break
        resolved = parent
    return resolved


def format_gib(byte_count: int) -> str:
    return f"{byte_count / (1024**3):.1f} GiB"


def disk_summary_entries(paths: Iterable[tuple[str, Path]]) -> list[DiskSummaryEntry]:
    entries: list[DiskSummaryEntry] = []
    for label, path in paths:
        probe = nearest_existing_path(path)
        usage = shutil.disk_usage(probe)
        entries.append(
            DiskSummaryEntry(
                label=label,
                path=probe,
                total_bytes=usage.total,
                used_bytes=usage.used,
                free_bytes=usage.free,
            )
        )
    return entries


def print_disk_summary(root: Path, label: str) -> None:
    paths = [("workspace", Path(os.environ.get("GITHUB_WORKSPACE") or root))]
    for env_name in ("RUNNER_TEMP", "CARGO_HOME", "CARGO_TARGET_DIR"):
        value = os.environ.get(env_name)
        if value:
            paths.append((env_name.lower(), Path(value)))

    print(f"Disk summary: {label}")
    print("| Label | Path | Total | Used | Free |")
    print("|---|---|---:|---:|---:|")
    for entry in disk_summary_entries(paths):
        print(
            f"| {entry.label} | `{entry.path}` | {format_gib(entry.total_bytes)} | "
            f"{format_gib(entry.used_bytes)} | {format_gib(entry.free_bytes)} |"
        )


def copy_asset(source: Path, destination_dir: Path, name: str) -> None:
    if not source.is_file():
        raise FileNotFoundError(f"expected build output does not exist: {source}")
    if not source.stat().st_size:
        raise ValueError(f"empty build output: {source}")
    expected = sha256_file(source)
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / name
    shutil.copy2(source, destination)
    if sha256_file(destination) != expected:
        destination.unlink()
        raise ValueError(f"SHA-256 mismatch copying {source} to {destination}")
    if os.environ.get("ZED_I18N_SHARD_CHECKSUMS") == "1":
        # CI consumes these before building debs and writing the public manifest.
        (destination_dir / f"{name}.sha256").write_text(
            f"{expected}  {name}\n", encoding="utf-8", newline="\n"
        )
    print(f"Collected {destination} (SHA-256 {expected})")


def collect_build_assets(
    zed_root: Path,
    platform: str,
    arch: str,
    distribution: DistributionConfig | None,
    dist_dir: Path,
    language: str | None,
) -> None:
    app = app_source_path(zed_root, platform, arch, distribution)
    if platform == "windows":
        portable = windows_portable_source_path(zed_root, arch, distribution)
        create_windows_portable_zip(zed_root, arch, portable)
        verify_windows_installer(app, zed_root / "inno" / arch, arch)
        copy_asset(portable, dist_dir, windows_portable_asset_name(language, arch))
    copy_asset(app, dist_dir, app_asset_name(language, platform, arch))


def build_shard(
    root: Path,
    platform: str,
    arch: str,
    bundle_target: str,
    languages: Iterable[str],
    dist_dir: Path,
    distribution_config: Path | None = None,
) -> None:
    config = load_project_config(root)
    zed_root = zed_checkout_path(root, config)
    ensure_inside_workspace(root, zed_root)
    distribution = (
        load_distribution_config(distribution_config) if distribution_config is not None else None
    )
    release_tag = os.environ.get("ZED_I18N_RELEASE_TAG") or os.environ.get("GITHUB_REF_NAME")
    repository = os.environ.get("ZED_I18N_REPOSITORY") or os.environ.get("GITHUB_REPOSITORY")

    for language in languages:
        reset_zed_checkout(zed_root)
        if platform == "windows":
            prepare_windows_bundle_script(zed_root)
        apply_language(root, zed_root, language)
        if distribution is not None:
            apply_distribution_patches(zed_root, distribution)
        patch_remote_server_build(zed_root, platform)
        env = bundle_env(
            zed_root,
            platform,
            distribution=distribution,
            language=language,
            release_tag=release_tag,
            repository=repository,
        )
        run_bundle_command_with_retry(
            platform,
            bundle_target,
            bundle_command(platform, arch, bundle_target),
            zed_root,
            env,
        )
        collect_build_assets(zed_root, platform, arch, distribution, dist_dir, language)

    reset_zed_checkout(zed_root)


UNIVERSAL_APPLY_MARKER = ".zed-i18n-universal.json"


def remove_universal_apply_marker(zed_root: Path) -> None:
    # The marker is untracked, so it survives `git reset --hard`. A stale
    # marker would make `apply_universal` silently skip the rewrite on a
    # reverted checkout and ship an unlocalized build.
    (zed_root / UNIVERSAL_APPLY_MARKER).unlink(missing_ok=True)


def apply_universal_localization(root: Path, zed_root: Path, config) -> None:
    remove_universal_apply_marker(zed_root)
    bundle_report = generate_runtime_bundles(root, zed_root, config)
    print(
        f"Generated runtime bundles for {bundle_report.locale_count} locales: "
        f"{bundle_report.message_count} messages, {bundle_report.raw_payload_bytes} bytes"
    )
    manifest = read_json(root / "manifest" / "ui-strings.json")
    report = apply_universal(root, zed_root, manifest)
    if not report.ok:
        raise RuntimeError("universal localization apply failed")
    print(
        f"Applied universal localization to {report.applied_occurrences} occurrences "
        f"across {len(report.dependency_crates)} crates"
    )


def build_universal(
    root: Path,
    platform: str,
    arch: str,
    bundle_target: str,
    dist_dir: Path,
    distribution_config: Path | None = None,
) -> None:
    config = load_project_config(root)
    zed_root = zed_checkout_path(root, config)
    ensure_inside_workspace(root, zed_root)
    distribution = (
        load_distribution_config(distribution_config) if distribution_config is not None else None
    )
    release_tag = os.environ.get("ZED_I18N_RELEASE_TAG") or os.environ.get("GITHUB_REF_NAME")
    repository = os.environ.get("ZED_I18N_REPOSITORY") or os.environ.get("GITHUB_REPOSITORY")

    reset_zed_checkout(zed_root)
    if platform == "windows":
        prepare_windows_bundle_script(zed_root)
    # The runtime rewrite must run on the pristine checkout: distribution
    # patches would shift the byte spans recorded in the manifest.
    apply_universal_localization(root, zed_root, config)
    if distribution is not None:
        apply_distribution_patches(zed_root, distribution)
    if platform == "macos":
        source_locale = load_locale_config(root / "config" / "locales.toml").source_locale
        patch_macos_bundle_localizations(zed_root, [source_locale, *release_locale_ids(root)])
    patch_remote_server_build(zed_root, platform)
    env = bundle_env(
        zed_root,
        platform,
        distribution=distribution,
        language=None,
        release_tag=release_tag,
        repository=repository,
        universal=True,
    )
    run_bundle_command_with_retry(
        platform,
        bundle_target,
        bundle_command(platform, arch, bundle_target),
        zed_root,
        env,
    )
    collect_build_assets(zed_root, platform, arch, distribution, dist_dir, None)

    reset_zed_checkout(zed_root)
    remove_universal_apply_marker(zed_root)


APP_PATTERNS = (
    # Universal assets: no locale segment, classified with locale=None.
    (
        re.compile(r"^zed-i18n-linux-(?P<arch>x86_64|aarch64)\.tar\.gz$"),
        "linux",
        "app",
    ),
    (
        re.compile(r"^zed-i18n-linux-(?P<arch>x86_64|aarch64)\.deb$"),
        "linux",
        "deb_package",
    ),
    (
        re.compile(r"^Zed-i18n-macos-(?P<arch>x86_64|aarch64)\.dmg$"),
        "macos",
        "app",
    ),
    (
        re.compile(r"^Zed-i18n-windows-(?P<arch>x86_64|aarch64)\.exe$"),
        "windows",
        "app",
    ),
    (
        re.compile(r"^Zed-i18n-windows-(?P<arch>x86_64|aarch64)\.zip$"),
        "windows",
        "portable_app",
    ),
    # Legacy per-locale assets.
    (
        re.compile(r"^zed-i18n-(?P<locale>.+)-linux-(?P<arch>x86_64|aarch64)\.tar\.gz$"),
        "linux",
        "app",
    ),
    (
        re.compile(r"^zed-i18n-(?P<locale>.+)-linux-(?P<arch>x86_64|aarch64)\.deb$"),
        "linux",
        "deb_package",
    ),
    (
        re.compile(r"^Zed-i18n-(?P<locale>.+)-macos-(?P<arch>x86_64|aarch64)\.dmg$"),
        "macos",
        "app",
    ),
    (
        re.compile(r"^Zed-i18n-(?P<locale>.+)-windows-(?P<arch>x86_64|aarch64)\.exe$"),
        "windows",
        "app",
    ),
    (
        re.compile(r"^Zed-i18n-(?P<locale>.+)-windows-(?P<arch>x86_64|aarch64)\.zip$"),
        "windows",
        "portable_app",
    ),
)
REMOTE_PATTERN = re.compile(
    r"^zed-remote-server-(?:linux|macos|windows)-(?:x86_64|aarch64)\.(?:gz|zip)$"
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def classify_asset(path: Path) -> dict[str, object]:
    name = path.name
    for pattern, platform, kind in APP_PATTERNS:
        match = pattern.match(name)
        if match:
            return {
                "name": name,
                "kind": kind,
                "locale": match.groupdict().get("locale"),
                "platform": platform,
                "arch": match.group("arch"),
            }

    raise ValueError(f"unrecognized release asset name: {name}")


def is_remote_server_asset(path: Path) -> bool:
    return REMOTE_PATTERN.match(path.name) is not None


def synthesize_locale_alias_assets(
    assets: list[dict[str, object]],
    alias_locales: Iterable[str],
) -> list[dict[str, object]]:
    """Duplicate every universal `app` asset once per legacy locale label.

    Pre-universal clients were built with a baked-in ZED_I18N_LOCALE and only
    match manifest entries carrying their own locale, so each label points at
    the same universal download. The aliases stay in the manifest indefinitely;
    removing them later only breaks the update check of leftover old clients,
    never the installed app.
    """
    aliases: list[dict[str, object]] = []
    for asset in assets:
        if asset.get("kind") != "app" or asset.get("locale") is not None:
            continue
        for locale in sorted(alias_locales):
            alias = dict(asset)
            alias["locale"] = locale
            aliases.append(alias)
    return aliases


def generate_release_metadata(
    root: Path,
    dist_dir: Path,
    manifest_path: Path,
    checksums_path: Path,
    release_tag: str | None,
    repository: str | None,
    run_id: str | None,
    expected_assets: Iterable[str] | None = None,
    alias_locales: Iterable[str] | None = None,
) -> None:
    config = load_project_config(root)
    excluded = {manifest_path.resolve(), checksums_path.resolve()}
    files = sorted(path for path in dist_dir.iterdir() if path.is_file() and path.resolve() not in excluded)
    assets: list[dict[str, object]] = []
    checksum_lines: list[str] = []
    i18n_revision = int(parse_i18n_revision(release_tag))

    for path in files:
        if is_remote_server_asset(path):
            continue
        checksum = sha256_file(path)
        info = classify_asset(path)
        info["size"] = path.stat().st_size
        info["sha256"] = checksum
        if repository and release_tag:
            info["download_url"] = (
                f"https://github.com/{repository}/releases/download/{release_tag}/{path.name}"
            )
        assets.append(info)
        checksum_lines.append(f"{checksum}  {path.name}")

    if expected_assets is not None:
        expected = set(expected_assets)
        actual = {asset["name"] for asset in assets}
        missing = sorted(expected - actual)
        unexpected = sorted(actual - expected)
        if missing or unexpected:
            details = []
            if missing:
                details.append("missing expected release assets: " + ", ".join(missing))
            if unexpected:
                details.append("unexpected release assets: " + ", ".join(unexpected))
            raise ValueError("; ".join(details))

    if alias_locales is not None:
        assets.extend(synthesize_locale_alias_assets(assets, alias_locales))

    manifest = {
        "schema": 2,
        "zed_version": config.zed_version,
        "zed_commit": config.zed_commit,
        "i18n_revision": i18n_revision,
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "release_tag": release_tag,
        "repository": repository,
        "latest_manifest_url": resolve_update_manifest_url(DistributionConfig(), repository),
        "run_id": run_id,
        "asset_count": len(assets),
        "assets": assets,
    }
    write_json(manifest_path, manifest)
    checksums_path.write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")


def generate_release_notes(manifest: dict[str, object], previous_tag: str) -> str:
    zed_version = str(manifest["zed_version"])
    release_tag = str(manifest["release_tag"])
    repository = str(manifest["repository"])

    lines = [
        f"Localized Zed build for {zed_version}.",
        "",
    ]
    if previous_tag:
        lines.extend(
            [
                (
                    f"Full Changelog: [`{previous_tag}...{release_tag}`]"
                    f"(https://github.com/{repository}/compare/{previous_tag}...{release_tag})"
                ),
                "",
            ]
        )
    lines.append("<!-- Add the manually summarized changelog here. -->")
    return "\n".join(lines) + "\n"


def resolve_workspace_path(root: Path, value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = root / path
    return ensure_inside_workspace(root, path.resolve())


def append_github_file(env_name: str, lines: Iterable[str]) -> None:
    path = os.environ.get(env_name)
    if not path:
        return
    with Path(path).open("a", encoding="utf-8", newline="\n") as file:
        for line in lines:
            file.write(f"{line}\n")


def github_actions_cargo_home(root: Path, platform: str) -> Path:
    if platform == "windows":
        workspace = Path(os.environ.get("GITHUB_WORKSPACE", root))
        anchor = workspace.anchor or workspace.drive
        if not anchor:
            return root / ".cargo-home"
        return Path(anchor) / "c"

    runner_temp = Path(os.environ.get("RUNNER_TEMP", root / ".tmp"))
    return runner_temp / "cargo-home"


def configure_github_rust_cache_env(root: Path, platform: str) -> None:
    cargo_home = github_actions_cargo_home(root, platform)
    cargo_bin = cargo_home / "bin"
    cargo_bin.mkdir(parents=True, exist_ok=True)

    if platform == "windows":
        subprocess.run(["git", "config", "--global", "core.longpaths", "true"], check=False)

    append_github_file(
        "GITHUB_ENV",
        [
            f"CARGO_HOME={cargo_home}",
            "CARGO_NET_GIT_FETCH_WITH_CLI=true",
        ],
    )
    append_github_file("GITHUB_PATH", [str(cargo_bin)])
    cargo_home_for_actions = str(cargo_home).replace("\\", "/")
    append_github_file("GITHUB_OUTPUT", [f"cargo-home={cargo_home_for_actions}"])

    print(f"Using CARGO_HOME={cargo_home}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m tools.zed_i18n.ci_release")
    parser.add_argument("--root", default=".", help="zed-i18n repository root")
    subparsers = parser.add_subparsers(dest="command", required=True)

    matrix_parser = subparsers.add_parser("matrix")
    matrix_parser.add_argument("--languages", default="all")
    matrix_parser.add_argument("--platforms", default="all")
    matrix_parser.add_argument("--shard-size", type=int, default=1)
    matrix_parser.add_argument("--mode", choices=BUILD_MODES, default="universal")

    build_parser = subparsers.add_parser("build-shard")
    build_parser.add_argument("--platform", required=True)
    build_parser.add_argument("--arch", required=True)
    build_parser.add_argument("--bundle-target", default="")
    build_parser.add_argument("--mode", choices=BUILD_MODES, default="universal")
    build_parser.add_argument(
        "--languages",
        default="",
        help="Locales to build in per-language mode. Ignored in universal mode.",
    )
    build_parser.add_argument("--dist-dir", required=True)
    build_parser.add_argument(
        "--distribution-config",
        help="Optional distribution patch config. Omit for an upstream-identical Zed build.",
    )

    debs_parser = subparsers.add_parser("build-debs")
    debs_parser.add_argument("--dist-dir", required=True)
    debs_parser.add_argument("--release-tag")
    debs_parser.add_argument("--repository")
    debs_parser.add_argument("--max-workers", type=int)

    metadata_parser = subparsers.add_parser("metadata")
    metadata_parser.add_argument("--dist-dir", required=True)
    metadata_parser.add_argument("--manifest", required=True)
    metadata_parser.add_argument("--checksums", required=True)
    metadata_parser.add_argument("--release-tag")
    metadata_parser.add_argument("--repository")
    metadata_parser.add_argument("--run-id")
    metadata_parser.add_argument("--mode", choices=BUILD_MODES, default="universal")
    metadata_parser.add_argument("--languages")
    metadata_parser.add_argument("--platforms")

    release_notes_parser = subparsers.add_parser("release-notes")
    release_notes_parser.add_argument("--manifest", required=True)
    release_notes_parser.add_argument("--output", required=True)
    release_notes_parser.add_argument("--previous-tag", required=True)

    rust_cache_parser = subparsers.add_parser("rust-cache-env")
    rust_cache_parser.add_argument("--platform", required=True, choices=["linux", "macos", "windows"])

    disk_parser = subparsers.add_parser("disk-summary")
    disk_parser.add_argument("--label", default="snapshot")

    return parser


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()

    try:
        if args.command == "matrix":
            write_github_matrix_outputs(
                root, args.languages, args.platforms, args.shard_size, args.mode
            )
            return 0
        if args.command == "disk-summary":
            print_disk_summary(root, args.label)
            return 0
        if args.command == "build-shard":
            dist_dir = ensure_inside_workspace(root, Path(args.dist_dir).resolve())
            distribution_config = (
                resolve_workspace_path(root, args.distribution_config)
                if args.distribution_config
                else None
            )
            if args.mode == "universal":
                build_universal(
                    root=root,
                    platform=args.platform,
                    arch=args.arch,
                    bundle_target=args.bundle_target,
                    dist_dir=dist_dir,
                    distribution_config=distribution_config,
                )
                return 0
            if not args.languages:
                raise ValueError("per-language build-shard requires --languages")
            build_shard(
                root=root,
                platform=args.platform,
                arch=args.arch,
                bundle_target=args.bundle_target,
                languages=select_languages(root, args.languages),
                dist_dir=dist_dir,
                distribution_config=distribution_config,
            )
            return 0
        if args.command == "build-debs":
            release_tag = (
                args.release_tag
                or os.environ.get("ZED_I18N_RELEASE_TAG")
                or os.environ.get("GITHUB_REF_NAME")
            )
            repository = (
                args.repository
                or os.environ.get("ZED_I18N_REPOSITORY")
                or os.environ.get("GITHUB_REPOSITORY")
            )
            debs = build_release_debs(
                root=root,
                dist_dir=ensure_inside_workspace(root, Path(args.dist_dir).resolve()),
                release_tag=release_tag,
                repository=repository,
                max_workers=args.max_workers,
            )
            if not debs:
                print("No Linux release archives found; no Debian packages were built.")
            for deb in debs:
                print(f"Built {deb.name} ({deb.stat().st_size} bytes)")
            return 0
        if args.command == "metadata":
            expected_assets = None
            alias_locales = None
            if args.mode == "universal":
                # The alias locales must cover every locale a legacy client may
                # have baked in, independent of this run's language selection.
                alias_locales = list_translation_languages(root)
                # No --platforms means a full release: expect every asset.
                expected_assets = expected_universal_asset_names(
                    select_platforms(args.platforms)
                )
            elif args.languages or args.platforms:
                expected_assets = expected_app_asset_names(
                    select_languages(root, args.languages),
                    select_platforms(args.platforms),
                )
            generate_release_metadata(
                root=root,
                dist_dir=ensure_inside_workspace(root, Path(args.dist_dir).resolve()),
                manifest_path=ensure_inside_workspace(root, Path(args.manifest).resolve()),
                checksums_path=ensure_inside_workspace(root, Path(args.checksums).resolve()),
                release_tag=args.release_tag,
                repository=args.repository,
                run_id=args.run_id,
                expected_assets=expected_assets,
                alias_locales=alias_locales,
            )
            return 0
        if args.command == "release-notes":
            manifest_path = ensure_inside_workspace(root, Path(args.manifest).resolve())
            output_path = ensure_inside_workspace(root, Path(args.output).resolve())
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                generate_release_notes(read_json(manifest_path), args.previous_tag),
                encoding="utf-8",
            )
            return 0
        if args.command == "rust-cache-env":
            configure_github_rust_cache_env(root, args.platform)
            return 0
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    parser.error(f"unknown command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
