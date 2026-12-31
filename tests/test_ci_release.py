import hashlib
import io
import json
import lzma
import os
import shutil
import struct
import subprocess
import unittest
import zipfile
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

from tools.zed_i18n.ci_release import (
    app_source_path,
    build_matrix,
    build_universal,
    bundle_env,
    classify_asset,
    configure_github_rust_cache_env,
    copy_asset,
    create_windows_portable_zip,
    disk_summary_entries,
    expected_app_asset_names,
    expected_universal_asset_names,
    generate_release_metadata,
    generate_release_notes,
    github_matrix_outputs,
    list_translation_languages,
    MACOS_TRANSIENT_BUNDLE_ERRORS,
    patch_linux_remote_server_build,
    patch_remote_server_build,
    patch_macos_dmg_create_transient_retries,
    patch_macos_bundle_transient_retries,
    patch_macos_git_download_transient_retries,
    run_bundle_command_with_retry,
    run_streaming_command,
    runner_override_env_name,
    SIGNING_ENV_VARS,
    select_platforms,
    verify_windows_installer,
    windows_signing_env_complete,
    windows_portable_required_entries,
)
from tools.zed_i18n.distribution import DistributionConfig


MACOS_GIT_DOWNLOAD_FIXTURE = r'''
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


MACOS_DMG_FIXTURE = r'''
        hdiutil create -volname Zed -srcfolder "${dmg_source_directory}" -ov -format UDZO "${dmg_file_path}"
        rm ${dmg_source_directory}/Applications
        echo "Adding license agreement to DMG"
        npm install --global dmg-license minimist
        dmg-license script/terms/terms.json "${dmg_file_path}"
        if [[ $can_code_sign = true ]]; then
            "${xcode_bin_dir_path}/stapler" staple "${dmg_file_path}"
        fi
'''


class CiReleaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_root = Path.cwd() / "tests" / ".tmp" / self._testMethodName
        shutil.rmtree(self.temp_root, ignore_errors=True)
        (self.temp_root / "translations").mkdir(parents=True)
        (self.temp_root / "config").mkdir()
        (self.temp_root / "config" / "project.toml").write_text(
            'zed_version = "v1.2.5"\n'
            'zed_repository = "https://github.com/zed-industries/zed"\n'
            'cache_dir = ".cache/zed"\n',
            encoding="utf-8",
        )
        self.enabled_locales: list[str] = []
        self.write_locales_config()

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_root, ignore_errors=True)

    def write_locales_config(self) -> None:
        entries = ['source_locale = "en-US"\n']
        for locale in ["en-US", *self.enabled_locales]:
            entries.append(
                "\n[[locale]]\n"
                f'id = "{locale}"\n'
                f'english_name = "{locale}"\n'
                f'native_name = "{locale}"\n'
                "aliases = []\n"
                'direction = "ltr"\n'
                "enabled = true\n"
            )
        (self.temp_root / "config" / "locales.toml").write_text(
            "".join(entries), encoding="utf-8"
        )

    def write_translation(self, language: str) -> None:
        (self.temp_root / "translations" / f"{language}.json").write_text(
            "{}\n",
            encoding="utf-8",
        )
        if language not in self.enabled_locales:
            self.enabled_locales.append(language)
            self.write_locales_config()

    def write_zed_cargo_toml(self) -> None:
        cargo_toml = self.temp_root / "crates" / "zed" / "Cargo.toml"
        cargo_toml.parent.mkdir(parents=True)
        cargo_toml.write_text('[package]\nname = "zed"\nversion = "1.2.5"\n', encoding="utf-8")

    def test_lists_translation_languages_from_json_files(self) -> None:
        self.write_translation("ko-KR")
        self.write_translation("de-DE")
        (self.temp_root / "translations" / "README.md").write_text("", encoding="utf-8")

        self.assertEqual(list_translation_languages(self.temp_root), ["de-DE", "ko-KR"])

    def test_translation_languages_ignore_model_scoped_artifacts(self) -> None:
        self.write_translation("ko-KR")
        # Model-comparison artifacts are a documented storage format and must
        # never be treated as release locales.
        (self.temp_root / "translations" / "ko-KR.gpt-5.json").write_text(
            "{}\n", encoding="utf-8"
        )

        self.assertEqual(list_translation_languages(self.temp_root), ["ko-KR"])

    def test_translation_languages_require_final_files_for_enabled_locales(self) -> None:
        self.write_translation("ko-KR")
        (self.temp_root / "translations" / "ko-KR.json").unlink()

        with self.assertRaisesRegex(ValueError, "missing final translation files: ko-KR"):
            list_translation_languages(self.temp_root)

    def test_build_matrix_shards_languages_for_each_platform(self) -> None:
        for language in ["cs-CZ", "de-DE", "es-ES", "fr-FR", "ko-KR"]:
            self.write_translation(language)

        languages, rows = build_matrix(
            self.temp_root,
            language_spec="all",
            platform_spec="linux-x86_64,macos-aarch64",
            shard_size=2,
            mode="per-language",
        )

        self.assertEqual(languages, ["cs-CZ", "de-DE", "es-ES", "fr-FR", "ko-KR"])
        self.assertEqual(len(rows), 6)
        self.assertEqual(
            [row["id"] for row in rows],
            [
                "linux-x86_64-shard-1",
                "linux-x86_64-shard-2",
                "linux-x86_64-shard-3",
                "macos-aarch64-shard-1",
                "macos-aarch64-shard-2",
                "macos-aarch64-shard-3",
            ],
        )
        self.assertEqual(rows[0]["languages"], "cs-CZ,de-DE")
        self.assertNotIn("include_remote", rows[0])
        self.assertEqual(rows[3]["platform"], "macos")
        self.assertEqual(rows[3]["runner"], "macos-15")

    def test_build_matrix_uses_locale_names_for_single_language_shards(self) -> None:
        for language in ["de-DE", "ko-KR"]:
            self.write_translation(language)

        _, rows = build_matrix(
            self.temp_root,
            language_spec="all",
            platform_spec="linux-x86_64",
            shard_size=1,
            mode="per-language",
        )

        self.assertEqual([row["id"] for row in rows], ["linux-x86_64-de-DE", "linux-x86_64-ko-KR"])
        self.assertEqual(
            [row["artifact"] for row in rows],
            ["zed-i18n-linux-x86_64-de-DE", "zed-i18n-linux-x86_64-ko-KR"],
        )
        self.assertEqual([row["languages"] for row in rows], ["de-DE", "ko-KR"])
        self.assertEqual([row["mode"] for row in rows], ["per-language", "per-language"])

    def test_per_language_matrix_defaults_to_single_language_shards(self) -> None:
        for language in ["de-DE", "ko-KR"]:
            self.write_translation(language)

        _, rows = build_matrix(
            self.temp_root,
            language_spec="all",
            platform_spec="linux-x86_64",
            mode="per-language",
        )

        self.assertEqual([row["id"] for row in rows], ["linux-x86_64-de-DE", "linux-x86_64-ko-KR"])

    def test_build_matrix_defaults_to_one_universal_build_per_platform(self) -> None:
        for language in ["de-DE", "ko-KR"]:
            self.write_translation(language)

        languages, rows = build_matrix(
            self.temp_root,
            language_spec="all",
            platform_spec="linux-x86_64,windows-aarch64",
        )

        # Universal rows carry no languages; the language list only drives the
        # validation job.
        self.assertEqual(languages, ["de-DE", "ko-KR"])
        self.assertEqual([row["id"] for row in rows], ["linux-x86_64", "windows-aarch64"])
        self.assertEqual([row["mode"] for row in rows], ["universal", "universal"])
        self.assertEqual([row["languages"] for row in rows], ["", ""])
        self.assertEqual(
            [row["artifact"] for row in rows],
            ["zed-i18n-linux-x86_64", "zed-i18n-windows-aarch64"],
        )

    def test_universal_matrix_always_validates_every_release_locale(self) -> None:
        for language in ["de-DE", "ja-JP", "ko-KR"]:
            self.write_translation(language)

        # A narrower language filter must not shrink the validation list: the
        # universal build bundles every enabled translation regardless.
        languages, rows = build_matrix(
            self.temp_root,
            language_spec="ko-KR",
            platform_spec="linux-x86_64",
            mode="universal",
        )

        self.assertEqual(languages, ["de-DE", "ja-JP", "ko-KR"])
        self.assertEqual(len(rows), 1)

        with self.assertRaisesRegex(ValueError, "unknown language"):
            build_matrix(
                self.temp_root,
                language_spec="xx-XX",
                platform_spec="linux-x86_64",
                mode="universal",
            )

    def test_universal_matrix_outputs_report_six_builds_for_all_platforms(self) -> None:
        self.write_translation("ko-KR")

        outputs = github_matrix_outputs(
            self.temp_root,
            language_spec="all",
            platform_spec="all",
            shard_size=1,
            mode="universal",
        )

        self.assertEqual(outputs["build-count"], "6")
        self.assertEqual(outputs["linux-build-count"], "2")
        self.assertEqual(outputs["macos-build-count"], "2")
        self.assertEqual(outputs["windows-build-count"], "2")
        self.assertEqual(outputs["languages"], "ko-KR")

    def test_github_matrix_outputs_split_rows_by_platform(self) -> None:
        for language in ["de-DE", "ko-KR"]:
            self.write_translation(language)

        outputs = github_matrix_outputs(
            self.temp_root,
            language_spec="all",
            platform_spec="linux-x86_64,macos-aarch64,windows-x86_64",
            shard_size=1,
            mode="per-language",
        )

        self.assertEqual(outputs["build-count"], "6")
        self.assertEqual(outputs["linux-build-count"], "2")
        self.assertEqual(outputs["macos-build-count"], "2")
        self.assertEqual(outputs["windows-build-count"], "2")
        linux_matrix = json.loads(outputs["linux-matrix"])
        macos_matrix = json.loads(outputs["macos-matrix"])
        windows_matrix = json.loads(outputs["windows-matrix"])
        self.assertEqual(
            [row["id"] for row in linux_matrix["include"]],
            ["linux-x86_64-de-DE", "linux-x86_64-ko-KR"],
        )
        self.assertEqual(
            [row["id"] for row in macos_matrix["include"]],
            ["macos-aarch64-de-DE", "macos-aarch64-ko-KR"],
        )
        self.assertEqual(
            [row["id"] for row in windows_matrix["include"]],
            ["windows-x86_64-de-DE", "windows-x86_64-ko-KR"],
        )

    def test_select_platform_family_expands_to_architectures(self) -> None:
        platforms = select_platforms("linux,windows-x86_64")

        self.assertEqual(
            [platform.id for platform in platforms],
            ["linux-x86_64", "linux-aarch64", "windows-x86_64"],
        )

    def test_build_matrix_allows_runner_overrides_from_environment(self) -> None:
        self.write_translation("ko-KR")
        env = {runner_override_env_name("windows-x86_64"): "self-32vcpu-windows-2022"}

        with patch.dict("os.environ", env, clear=False):
            _, rows = build_matrix(
                self.temp_root,
                language_spec="ko-KR",
                platform_spec="windows-x86_64",
                mode="per-language",
            )

        self.assertEqual(rows[0]["runner"], "self-32vcpu-windows-2022")

    def test_build_matrix_allows_json_runner_label_overrides(self) -> None:
        self.write_translation("ko-KR")
        env = {runner_override_env_name("windows-x86_64"): '["self-hosted","Windows","X64"]'}

        with patch.dict("os.environ", env, clear=False):
            _, rows = build_matrix(
                self.temp_root,
                language_spec="ko-KR",
                platform_spec="windows-x86_64",
                mode="per-language",
            )

        self.assertEqual(rows[0]["runner"], ["self-hosted", "Windows", "X64"])

    def test_classifies_only_app_assets(self) -> None:
        self.assertEqual(
            classify_asset(Path("zed-i18n-ko-KR-linux-x86_64.tar.gz")),
            {
                "name": "zed-i18n-ko-KR-linux-x86_64.tar.gz",
                "kind": "app",
                "locale": "ko-KR",
                "platform": "linux",
                "arch": "x86_64",
            },
        )
        with self.assertRaises(ValueError):
            classify_asset(Path("zed-remote-server-windows-aarch64.zip"))

        self.assertEqual(
            classify_asset(Path("zed-i18n-ko-KR-linux-x86_64.deb")),
            {
                "name": "zed-i18n-ko-KR-linux-x86_64.deb",
                "kind": "deb_package",
                "locale": "ko-KR",
                "platform": "linux",
                "arch": "x86_64",
            },
        )

        self.assertEqual(
            classify_asset(Path("Zed-i18n-ko-KR-windows-x86_64.zip")),
            {
                "name": "Zed-i18n-ko-KR-windows-x86_64.zip",
                "kind": "portable_app",
                "locale": "ko-KR",
                "platform": "windows",
                "arch": "x86_64",
            },
        )

    def test_classifies_universal_assets_without_locale(self) -> None:
        self.assertEqual(
            classify_asset(Path("zed-i18n-linux-x86_64.tar.gz")),
            {
                "name": "zed-i18n-linux-x86_64.tar.gz",
                "kind": "app",
                "locale": None,
                "platform": "linux",
                "arch": "x86_64",
            },
        )
        self.assertEqual(
            classify_asset(Path("zed-i18n-linux-aarch64.deb"))["kind"],
            "deb_package",
        )
        self.assertIsNone(classify_asset(Path("Zed-i18n-macos-aarch64.dmg"))["locale"])
        self.assertIsNone(classify_asset(Path("Zed-i18n-windows-x86_64.exe"))["locale"])
        self.assertEqual(
            classify_asset(Path("Zed-i18n-windows-aarch64.zip")),
            {
                "name": "Zed-i18n-windows-aarch64.zip",
                "kind": "portable_app",
                "locale": None,
                "platform": "windows",
                "arch": "aarch64",
            },
        )

    def test_expected_universal_asset_names_cover_all_release_files(self) -> None:
        platforms = select_platforms("all")

        self.assertEqual(
            expected_universal_asset_names(platforms),
            [
                "Zed-i18n-macos-aarch64.dmg",
                "Zed-i18n-macos-x86_64.dmg",
                "Zed-i18n-windows-aarch64.exe",
                "Zed-i18n-windows-aarch64.zip",
                "Zed-i18n-windows-x86_64.exe",
                "Zed-i18n-windows-x86_64.zip",
                "zed-i18n-linux-aarch64.deb",
                "zed-i18n-linux-aarch64.tar.gz",
                "zed-i18n-linux-x86_64.deb",
                "zed-i18n-linux-x86_64.tar.gz",
            ],
        )

    def test_generates_manifest_and_checksums(self) -> None:
        dist_dir = self.temp_root / "dist"
        dist_dir.mkdir()
        (dist_dir / "zed-i18n-ko-KR-linux-x86_64.tar.gz").write_text("app", encoding="utf-8")
        (dist_dir / "zed-remote-server-linux-x86_64.gz").write_text("server", encoding="utf-8")

        generate_release_metadata(
            root=self.temp_root,
            dist_dir=dist_dir,
            manifest_path=dist_dir / "manifest.json",
            checksums_path=dist_dir / "SHA256SUMS.txt",
            release_tag="v1.2.5-i18n.1",
            repository="owner/repo",
            run_id="123",
        )

        manifest = json.loads((dist_dir / "manifest.json").read_text(encoding="utf-8"))
        checksums = (dist_dir / "SHA256SUMS.txt").read_text(encoding="utf-8")

        self.assertEqual(manifest["zed_version"], "v1.2.5")
        self.assertEqual(manifest["release_tag"], "v1.2.5-i18n.1")
        self.assertEqual(manifest["asset_count"], 1)
        self.assertEqual([asset["kind"] for asset in manifest["assets"]], ["app"])
        self.assertIn("zed-i18n-ko-KR-linux-x86_64.tar.gz", checksums)
        self.assertNotIn("zed-remote-server-linux-x86_64.gz", checksums)

    def test_expected_app_asset_names_follow_selected_languages_and_platforms(self) -> None:
        platforms = select_platforms("linux-x86_64,windows-aarch64")

        self.assertEqual(
            expected_app_asset_names(["ko-KR", "ja-JP"], platforms),
            [
                "Zed-i18n-ja-JP-windows-aarch64.exe",
                "Zed-i18n-ja-JP-windows-aarch64.zip",
                "Zed-i18n-ko-KR-windows-aarch64.exe",
                "Zed-i18n-ko-KR-windows-aarch64.zip",
                "zed-i18n-ja-JP-linux-x86_64.deb",
                "zed-i18n-ja-JP-linux-x86_64.tar.gz",
                "zed-i18n-ko-KR-linux-x86_64.deb",
                "zed-i18n-ko-KR-linux-x86_64.tar.gz",
            ],
        )

    def test_release_metadata_rejects_missing_expected_assets(self) -> None:
        dist_dir = self.temp_root / "dist"
        dist_dir.mkdir()
        (dist_dir / "zed-i18n-ko-KR-linux-x86_64.tar.gz").write_text("app", encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "missing expected release assets"):
            generate_release_metadata(
                root=self.temp_root,
                dist_dir=dist_dir,
                manifest_path=dist_dir / "manifest.json",
                checksums_path=dist_dir / "SHA256SUMS.txt",
                release_tag="v1.2.5-i18n.1",
                repository="owner/repo",
                run_id="123",
                expected_assets=[
                    "zed-i18n-ko-KR-linux-x86_64.tar.gz",
                    "Zed-i18n-ko-KR-windows-x86_64.exe",
                ],
            )

    def test_manifest_includes_update_urls_and_i18n_revision(self) -> None:
        dist_dir = self.temp_root / "dist"
        dist_dir.mkdir()
        (dist_dir / "Zed-i18n-ko-KR-windows-x86_64.exe").write_text("app", encoding="utf-8")
        (dist_dir / "Zed-i18n-ko-KR-windows-x86_64.zip").write_text("portable", encoding="utf-8")

        generate_release_metadata(
            root=self.temp_root,
            dist_dir=dist_dir,
            manifest_path=dist_dir / "manifest.json",
            checksums_path=dist_dir / "SHA256SUMS.txt",
            release_tag="v1.2.5-i18n.5",
            repository="owner/repo",
            run_id="123",
        )

        manifest = json.loads((dist_dir / "manifest.json").read_text(encoding="utf-8"))

        self.assertEqual(manifest["i18n_revision"], 5)
        self.assertEqual(
            manifest["latest_manifest_url"],
            "https://github.com/owner/repo/releases/latest/download/manifest.json",
        )
        self.assertEqual(
            manifest["assets"][0]["download_url"],
            "https://github.com/owner/repo/releases/download/v1.2.5-i18n.5/Zed-i18n-ko-KR-windows-x86_64.exe",
        )
        self.assertEqual(manifest["assets"][1]["kind"], "portable_app")
        self.assertEqual(
            manifest["assets"][1]["download_url"],
            "https://github.com/owner/repo/releases/download/v1.2.5-i18n.5/Zed-i18n-ko-KR-windows-x86_64.zip",
        )

    def test_universal_metadata_adds_locale_alias_entries_for_legacy_clients(self) -> None:
        for language in ["de-DE", "ko-KR"]:
            self.write_translation(language)
        dist_dir = self.temp_root / "dist"
        dist_dir.mkdir()
        (dist_dir / "zed-i18n-linux-x86_64.tar.gz").write_text("app", encoding="utf-8")
        (dist_dir / "zed-i18n-linux-x86_64.deb").write_text("deb", encoding="utf-8")
        (dist_dir / "Zed-i18n-windows-x86_64.exe").write_text("exe", encoding="utf-8")
        (dist_dir / "Zed-i18n-windows-x86_64.zip").write_text("zip", encoding="utf-8")

        generate_release_metadata(
            root=self.temp_root,
            dist_dir=dist_dir,
            manifest_path=dist_dir / "manifest.json",
            checksums_path=dist_dir / "SHA256SUMS.txt",
            release_tag="v1.2.5-i18n.6",
            repository="owner/repo",
            run_id="123",
            expected_assets=[
                "zed-i18n-linux-x86_64.tar.gz",
                "zed-i18n-linux-x86_64.deb",
                "Zed-i18n-windows-x86_64.exe",
                "Zed-i18n-windows-x86_64.zip",
            ],
            alias_locales=["de-DE", "ko-KR"],
        )

        manifest = json.loads((dist_dir / "manifest.json").read_text(encoding="utf-8"))
        checksums = (dist_dir / "SHA256SUMS.txt").read_text(encoding="utf-8")
        assets = manifest["assets"]

        # 4 real files + 2 app assets × 2 alias locales.
        self.assertEqual(manifest["asset_count"], 8)
        universal_apps = [
            asset for asset in assets if asset["kind"] == "app" and asset["locale"] is None
        ]
        aliases = [
            asset for asset in assets if asset["kind"] == "app" and asset["locale"] is not None
        ]
        self.assertEqual(len(universal_apps), 2)
        self.assertEqual(len(aliases), 4)
        self.assertEqual(
            sorted({alias["locale"] for alias in aliases}), ["de-DE", "ko-KR"]
        )
        # Aliases only mirror app assets; portable/deb assets stay universal.
        self.assertEqual(
            {asset["kind"] for asset in assets if asset["locale"] is not None},
            {"app"},
        )
        by_name = {}
        for asset in universal_apps:
            by_name[asset["name"]] = asset
        for alias in aliases:
            original = by_name[alias["name"]]
            self.assertEqual(alias["sha256"], original["sha256"])
            self.assertEqual(alias["size"], original["size"])
            self.assertEqual(alias["download_url"], original["download_url"])
            self.assertEqual(alias["platform"], original["platform"])
            self.assertEqual(alias["arch"], original["arch"])
        # Checksums list only real files, never alias entries.
        self.assertEqual(len(checksums.strip().splitlines()), 4)

    def test_universal_metadata_rejects_leftover_per_locale_assets(self) -> None:
        dist_dir = self.temp_root / "dist"
        dist_dir.mkdir()
        (dist_dir / "zed-i18n-linux-x86_64.tar.gz").write_text("app", encoding="utf-8")
        (dist_dir / "zed-i18n-ko-KR-linux-x86_64.tar.gz").write_text("old", encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "unexpected release assets"):
            generate_release_metadata(
                root=self.temp_root,
                dist_dir=dist_dir,
                manifest_path=dist_dir / "manifest.json",
                checksums_path=dist_dir / "SHA256SUMS.txt",
                release_tag="v1.2.5-i18n.6",
                repository="owner/repo",
                run_id="123",
                expected_assets=["zed-i18n-linux-x86_64.tar.gz"],
            )

    def test_generates_draft_release_notes_from_manifest_assets(self) -> None:
        release_tag = "v1.2.5-i18n.1"
        base_url = f"https://github.com/owner/repo/releases/download/{release_tag}"
        manifest = {
            "zed_version": "v1.2.5",
            "release_tag": release_tag,
            "repository": "owner/repo",
            "assets": [
                {
                    "kind": "app",
                    "locale": "ko-KR",
                    "platform": "linux",
                    "arch": "x86_64",
                    "download_url": f"{base_url}/zed-i18n-ko-KR-linux-x86_64.tar.gz",
                },
                {
                    "kind": "app",
                    "locale": "ko-KR",
                    "platform": "linux",
                    "arch": "aarch64",
                    "download_url": f"{base_url}/zed-i18n-ko-KR-linux-aarch64.tar.gz",
                },
                {
                    "kind": "app",
                    "locale": "ko-KR",
                    "platform": "macos",
                    "arch": "aarch64",
                    "download_url": f"{base_url}/Zed-i18n-ko-KR-macos-aarch64.dmg",
                },
                {
                    "kind": "app",
                    "locale": "ko-KR",
                    "platform": "windows",
                    "arch": "x86_64",
                    "download_url": f"{base_url}/Zed-i18n-ko-KR-windows-x86_64.exe",
                },
                {
                    "kind": "portable_app",
                    "locale": "ko-KR",
                    "platform": "windows",
                    "arch": "x86_64",
                    "download_url": f"{base_url}/Zed-i18n-ko-KR-windows-x86_64.zip",
                },
            ],
        }

        notes = generate_release_notes(manifest, "v1.2.4-i18n.1")

        self.assertEqual(
            notes,
            "Localized Zed build for v1.2.5.\n\n"
            "Full Changelog: [`v1.2.4-i18n.1...v1.2.5-i18n.1`](https://github.com/owner/repo/compare/v1.2.4-i18n.1...v1.2.5-i18n.1)\n\n"
            "<!-- Add the manually summarized changelog here. -->\n",
        )
        self.assertNotIn(".zip)", notes)

    def test_generates_release_notes_without_changelog_when_previous_tag_is_empty(self) -> None:
        release_tag = "v1.2.5-i18n.1"
        base_url = f"https://github.com/owner/repo/releases/download/{release_tag}"
        manifest = {
            "zed_version": "v1.2.5",
            "release_tag": release_tag,
            "repository": "owner/repo",
            "assets": [
                {
                    "kind": "app",
                    "locale": "ko-KR",
                    "platform": "windows",
                    "arch": "x86_64",
                    "download_url": f"{base_url}/Zed-i18n-ko-KR-windows-x86_64.exe",
                },
            ],
        }

        notes = generate_release_notes(manifest, "")

        self.assertEqual(
            notes,
            "Localized Zed build for v1.2.5.\n\n"
            "<!-- Add the manually summarized changelog here. -->\n",
        )
        self.assertNotIn("Full Changelog", notes)

    def test_generates_universal_release_notes_without_notice_or_download_table(self) -> None:
        release_tag = "v1.2.5-i18n.6"
        base_url = f"https://github.com/owner/repo/releases/download/{release_tag}"

        def universal_asset(kind: str, platform: str, arch: str, name: str) -> dict:
            return {
                "kind": kind,
                "locale": None,
                "platform": platform,
                "arch": arch,
                "download_url": f"{base_url}/{name}",
            }

        manifest = {
            "zed_version": "v1.2.5",
            "release_tag": release_tag,
            "repository": "owner/repo",
            "assets": [
                universal_asset("app", "linux", "x86_64", "zed-i18n-linux-x86_64.tar.gz"),
                universal_asset("deb_package", "linux", "x86_64", "zed-i18n-linux-x86_64.deb"),
                universal_asset("app", "macos", "aarch64", "Zed-i18n-macos-aarch64.dmg"),
                universal_asset("app", "windows", "x86_64", "Zed-i18n-windows-x86_64.exe"),
                universal_asset(
                    "portable_app", "windows", "x86_64", "Zed-i18n-windows-x86_64.zip"
                ),
                # Locale alias entries for legacy clients must not re-create
                # the per-language table.
                {
                    "kind": "app",
                    "locale": "ko-KR",
                    "platform": "windows",
                    "arch": "x86_64",
                    "download_url": f"{base_url}/Zed-i18n-windows-x86_64.exe",
                },
            ],
        }

        notes = generate_release_notes(manifest, "v1.2.4-i18n.1")

        self.assertEqual(
            notes,
            "Localized Zed build for v1.2.5.\n\n"
            "Full Changelog: [`v1.2.4-i18n.1...v1.2.5-i18n.6`](https://github.com/owner/repo/compare/v1.2.4-i18n.1...v1.2.5-i18n.6)\n\n"
            "<!-- Add the manually summarized changelog here. -->\n",
        )

    def test_windows_app_source_path_uses_distribution_setup_name(self) -> None:
        config = DistributionConfig(windows_setup_name="Zed-i18n")

        self.assertEqual(
            app_source_path(self.temp_root, "windows", "x86_64", config),
            self.temp_root / "target" / "Zed-i18n-x86_64.exe",
        )

    def test_creates_windows_portable_zip_from_installer_payload(self) -> None:
        payload = self.temp_root / "inno" / "x86_64"
        for path in [
            payload / "Zed.exe",
            payload / "bin" / "zed.exe",
            payload / "bin" / "zed",
            payload / "tools" / "auto_update_helper.exe",
            payload / "appx" / "Zed.appx",
            payload / "appx" / "Logo.png",
            payload / "appx" / "explorer_command.dll",
            payload / "x64" / "OpenConsole.exe",
            payload / "arm64" / "OpenConsole.exe",
            payload / "conpty.dll",
            payload / "zed.iss",
        ]:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(path.name, encoding="utf-8")

        destination = self.temp_root / "target" / "Zed-x86_64.zip"
        create_windows_portable_zip(self.temp_root, "x86_64", destination)

        with zipfile.ZipFile(destination) as archive:
            names = sorted(archive.namelist())

        self.assertEqual(
            names,
            [
                "Zed.exe",
                "appx/Logo.png",
                "appx/Zed.appx",
                "appx/explorer_command.dll",
                "arm64/OpenConsole.exe",
                "bin/zed",
                "bin/zed.exe",
                "conpty.dll",
                "tools/auto_update_helper.exe",
                "x64/OpenConsole.exe",
            ],
        )

    def test_windows_portable_zip_rejects_incomplete_payload(self) -> None:
        payload = self.temp_root / "inno" / "aarch64"
        for path in [
            payload / "Zed.exe",
            payload / "bin" / "zed.exe",
            payload / "bin" / "zed",
            payload / "tools" / "auto_update_helper.exe",
            payload / "appx" / "Zed.appx",
            payload / "appx" / "Logo.png",
            payload / "appx" / "explorer_command.dll",
            payload / "arm64" / "OpenConsole.exe",
        ]:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(path.name, encoding="utf-8")

        with self.assertRaisesRegex(FileNotFoundError, "conpty.dll"):
            create_windows_portable_zip(
                self.temp_root,
                "aarch64",
                self.temp_root / "target" / "Zed-aarch64.zip",
            )

    def test_windows_zip_rejects_changed_contents_even_with_valid_crc(self) -> None:
        for name in windows_portable_required_entries("aarch64"):
            path = self.temp_root / "inno" / "aarch64" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"original")
        original_write = zipfile.ZipFile.write

        def corrupt(archive, source, name):
            if name == "Zed.exe":
                archive.writestr(name, bytes(8))
            else:
                original_write(archive, source, name)

        with patch.object(zipfile.ZipFile, "write", corrupt):
            with self.assertRaisesRegex(ValueError, "Zed.exe"):
                create_windows_portable_zip(self.temp_root, "aarch64", self.temp_root / "app.zip")

    def test_collection_rejects_empty_and_corrupt_copies(self) -> None:
        source = self.temp_root / "app.dmg"
        dist = self.temp_root / "dist"
        source.touch()
        with self.assertRaisesRegex(ValueError, "empty"):
            copy_asset(source, dist, "app.dmg")
        source.write_bytes(b"good")
        with patch("shutil.copy2", side_effect=lambda src, dst: dst.write_bytes(b"oops")):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                copy_asset(source, dist, "app.dmg")
        self.assertFalse((dist / "app.dmg").exists())
        with patch.dict(os.environ, {"ZED_I18N_SHARD_CHECKSUMS": "1"}):
            copy_asset(source, dist, "app.dmg")
        self.assertEqual(
            (dist / "app.dmg.sha256").read_bytes(),
            hashlib.sha256(b"good").hexdigest().encode() + b"  app.dmg\n",
        )

    def test_inno_setup_detects_truncation_and_corruption_without_installing(self) -> None:
        installer = self.temp_root / "setup.exe"
        for entry in windows_portable_required_entries("aarch64"):
            path = self.temp_root / entry
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"input")
        stream = lzma.compress(b"input" * 1000, format=lzma.FORMAT_ALONE)
        payload = b"zlb\x1a" + stream[:5] + stream[13:]
        data = 2 + 64
        metadata = data + len(payload)
        table = b"rDlPtS\xcd\xe6\xd7\x7b\x0b\x2a" + struct.pack(
            "<IQQIIQQI", 2, metadata + 25, metadata + 21, 0, 0, metadata, data, 0
        )
        header = b"MZ" + table + struct.pack("<I", zlib.crc32(table))
        image = header + payload + b"Inno Setup Setup Data" + b"stub"
        with patch.dict(os.environ, {"AZURE_TENANT_ID": ""}):
            installer.write_bytes(image)
            verify_windows_installer(installer, self.temp_root, "aarch64")
            for broken in (
                image[:-1],
                image[:25] + bytes(10) + image[35:],
                image[:data + 9] + bytes(len(payload) - 9) + image[metadata:],
            ):
                installer.write_bytes(broken)
                with self.assertRaises((ValueError, lzma.LZMAError)):
                    verify_windows_installer(installer, self.temp_root, "aarch64")

    def test_build_universal_declares_bundled_locales_only_on_macos(self) -> None:
        self.write_translation("ja-JP")
        self.write_translation("ko-KR")
        zed_root = self.temp_root / ".cache" / "zed" / "v1.2.5"
        zed_root.mkdir(parents=True)
        module = "tools.zed_i18n.ci_release"

        for platform, expected in (
            ("macos", [call(zed_root, ["en-US", "ja-JP", "ko-KR"])]),
            ("linux", []),
        ):
            with (
                self.subTest(platform=platform),
                patch(f"{module}.reset_zed_checkout"),
                patch(f"{module}.apply_universal_localization"),
                patch(f"{module}.patch_macos_bundle_localizations") as localizations,
                patch(f"{module}.patch_remote_server_build"),
                patch(f"{module}.bundle_env"),
                patch(f"{module}.run_bundle_command_with_retry"),
                patch(f"{module}.collect_build_assets"),
            ):
                build_universal(
                    root=self.temp_root,
                    platform=platform,
                    arch="aarch64",
                    bundle_target="",
                    dist_dir=self.temp_root / "dist",
                )
                self.assertEqual(localizations.mock_calls, expected)

    def test_build_universal_rewrites_runtime_before_distribution_patches(self) -> None:
        self.write_translation("ko-KR")
        (self.temp_root / "manifest").mkdir()
        (self.temp_root / "manifest" / "ui-strings.json").write_text("{}\n", encoding="utf-8")
        zed_root = self.temp_root / ".cache" / "zed" / "v1.2.5"
        cargo_toml = zed_root / "crates" / "zed" / "Cargo.toml"
        cargo_toml.parent.mkdir(parents=True)
        cargo_toml.write_text('[package]\nname = "zed"\nversion = "1.2.5"\n', encoding="utf-8")
        distribution_config = self.temp_root / "distribution.toml"
        distribution_config.write_text("", encoding="utf-8")
        dist_dir = self.temp_root / "dist"

        manager = MagicMock()
        environment = {
            "ZED_I18N_RELEASE_TAG": "v1.2.5-i18n.7",
            "ZED_I18N_REPOSITORY": "owner/repo",
            "ZED_I18N_LOCALE": "ko-KR",
        }
        with (
            patch("tools.zed_i18n.ci_release.reset_zed_checkout") as reset,
            patch("tools.zed_i18n.ci_release.remove_universal_apply_marker") as marker,
            patch("tools.zed_i18n.ci_release.generate_runtime_bundles") as generate,
            patch("tools.zed_i18n.ci_release.apply_universal") as apply_universal_mock,
            patch("tools.zed_i18n.ci_release.apply_distribution_patches") as distribution,
            patch("tools.zed_i18n.ci_release.patch_remote_server_build") as remote_server,
            patch("tools.zed_i18n.ci_release.run_bundle_command_with_retry") as bundle,
            patch("tools.zed_i18n.ci_release.copy_asset") as copy,
            patch.dict("os.environ", environment, clear=False),
        ):
            generate.return_value = SimpleNamespace(
                locale_count=1, message_count=2, format_count=0, raw_payload_bytes=3
            )
            apply_universal_mock.return_value = SimpleNamespace(
                ok=True,
                already_applied=False,
                applied_occurrences=5,
                dependency_crates=("zed",),
            )
            for name, mock in (
                ("reset", reset),
                ("marker", marker),
                ("generate", generate),
                ("apply_universal", apply_universal_mock),
                ("distribution", distribution),
                ("remote_server", remote_server),
                ("bundle", bundle),
                ("copy", copy),
            ):
                manager.attach_mock(mock, name)

            build_universal(
                root=self.temp_root,
                platform="linux",
                arch="x86_64",
                bundle_target="",
                dist_dir=dist_dir,
                distribution_config=distribution_config,
            )

        call_names = [name for name, _, _ in manager.mock_calls]
        # The runtime rewrite must land on the pristine checkout (before the
        # distribution patches, which would shift manifest byte spans), and a
        # stale marker must be removed right after each reset.
        self.assertEqual(
            call_names,
            [
                "reset",
                "marker",
                "generate",
                "apply_universal",
                "distribution",
                "remote_server",
                "bundle",
                "copy",
                "reset",
                "marker",
            ],
        )

        bundle_env_arg = bundle.call_args[0][4]
        self.assertNotIn("ZED_I18N_LOCALE", bundle_env_arg)
        self.assertEqual(bundle_env_arg["ZED_I18N_RELEASE_TAG"], "v1.2.5-i18n.7")
        self.assertEqual(bundle_env_arg["ZED_I18N_REVISION"], "7")
        self.assertEqual(
            bundle_env_arg["ZED_I18N_UPDATE_MANIFEST_URL"],
            "https://github.com/owner/repo/releases/latest/download/manifest.json",
        )

        self.assertEqual(copy.call_args[0][1], dist_dir)
        self.assertEqual(copy.call_args[0][2], "zed-i18n-linux-x86_64.tar.gz")

    def test_build_universal_fails_when_apply_reports_failure(self) -> None:
        self.write_translation("ko-KR")
        (self.temp_root / "manifest").mkdir()
        (self.temp_root / "manifest" / "ui-strings.json").write_text("{}\n", encoding="utf-8")

        with (
            patch("tools.zed_i18n.ci_release.reset_zed_checkout"),
            patch("tools.zed_i18n.ci_release.generate_runtime_bundles") as generate,
            patch("tools.zed_i18n.ci_release.apply_universal") as apply_universal_mock,
            patch("tools.zed_i18n.ci_release.run_bundle_command_with_retry") as bundle,
        ):
            generate.return_value = SimpleNamespace(
                locale_count=1, message_count=2, format_count=0, raw_payload_bytes=3
            )
            apply_universal_mock.return_value = SimpleNamespace(
                ok=False,
                already_applied=False,
                applied_occurrences=0,
                dependency_crates=(),
            )

            with self.assertRaisesRegex(RuntimeError, "universal localization apply failed"):
                build_universal(
                    root=self.temp_root,
                    platform="linux",
                    arch="x86_64",
                    bundle_target="",
                    dist_dir=self.temp_root / "dist",
                )

        bundle.assert_not_called()

    def test_windows_bundle_env_disables_ci_signing_when_values_are_empty(self) -> None:
        self.write_zed_cargo_toml()
        env = {"CI": "true", **{name: "" for name in SIGNING_ENV_VARS}}

        self.assertFalse(windows_signing_env_complete(env))
        with patch.dict("os.environ", env, clear=True):
            bundle = bundle_env(self.temp_root, "windows")

        self.assertNotIn("CI", bundle)

    def test_release_workflow_validates_universal_apply_contract(self) -> None:
        workflow = (Path.cwd() / ".github" / "workflows" / "i18n-release.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("Validate universal apply contract", workflow)
        self.assertIn("if: ${{ (inputs.build_mode || 'universal') == 'universal' }}", workflow)
        self.assertIn('ZED_I18N_REQUIRE_UNIVERSAL_CONTRACT: "1"', workflow)
        self.assertIn(
            "ZED_I18N_UNIVERSAL_CONTRACT_ZED_ROOT: .cache/zed/${{ needs.prepare.outputs.zed-version }}",
            workflow,
        )
        self.assertIn(
            "uv run python -m unittest tests.test_universal_apply_contracts", workflow
        )
        # The contract must run before any build job starts: it lives in the
        # validate job, which every build job depends on.
        self.assertLess(
            workflow.index("Validate universal apply contract"),
            workflow.index("\n  build-linux:\n"),
        )

    def test_release_workflow_defaults_to_universal_builds(self) -> None:
        workflow = (Path.cwd() / ".github" / "workflows" / "i18n-release.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("build_mode:", workflow)
        self.assertIn("- universal\n          - per-language", workflow.replace("\r\n", "\n"))
        self.assertIn("default: universal", workflow)
        self.assertIn("BUILD_MODE: ${{ inputs.build_mode || 'universal' }}", workflow)
        self.assertIn('--mode "$BUILD_MODE"', workflow)
        self.assertIn('--mode "${{ matrix.mode }}"', workflow)
        self.assertIn('--env "BUILD_MODE=${{ matrix.mode }}"', workflow)

    def test_release_workflow_enables_distribution_patches_for_tag_pushes(self) -> None:
        workflow = (Path.cwd() / ".github" / "workflows" / "i18n-release.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("DISTRIBUTION_PATCHES_ENABLED", workflow)
        self.assertIn(
            "github.event_name != 'workflow_dispatch' || inputs.distribution_patches",
            workflow,
        )
        self.assertNotIn("inputs.distribution_patches == false && ''", workflow)

    def test_release_workflow_validates_zed_patch_contracts_before_build_jobs(self) -> None:
        workflow = (Path.cwd() / ".github" / "workflows" / "i18n-release.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("Fetch Zed source for patch contract tests", workflow)
        self.assertIn("Validate Zed patch contracts", workflow)
        self.assertIn("ZED_I18N_REQUIRE_ZED_PATCH_CONTRACT: \"1\"", workflow)
        self.assertIn(
            "ZED_I18N_PATCH_CONTRACT_ZED_ROOT: .cache/zed/${{ needs.prepare.outputs.zed-version }}",
            workflow,
        )
        self.assertIn("uv run python -m unittest tests.test_zed_patch_contracts", workflow)

    def test_release_workflow_uses_clear_publish_boundary(self) -> None:
        workflow = (Path.cwd() / ".github" / "workflows" / "i18n-release.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("permissions:\n  contents: read", workflow)
        self.assertIn("  publish:\n    name: Publish GitHub Release", workflow)
        self.assertIn("    permissions:\n      contents: write", workflow)
        self.assertIn("    environment:\n      name: release", workflow)
        self.assertIn("--verify-tag", workflow)
        self.assertNotIn("--clobber", workflow)

    def test_release_workflow_uses_explicit_repo_for_release_commands(self) -> None:
        workflow = (Path.cwd() / ".github" / "workflows" / "i18n-release.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn('gh release view "$RELEASE_TAG" --repo "$GITHUB_REPOSITORY"', workflow)
        self.assertIn('gh release create "$RELEASE_TAG" \\', workflow)
        self.assertIn('          --repo "$GITHUB_REPOSITORY" \\', workflow)
        self.assertIn(
            'gh release upload "$RELEASE_TAG" release-artifacts/* --repo "$GITHUB_REPOSITORY"',
            workflow,
        )
        self.assertIn(
            'gh release view "$RELEASE_TAG" --repo "$GITHUB_REPOSITORY" --json assets',
            workflow,
        )

    def test_publish_existing_release_assets_workflow_reuses_combined_artifact(self) -> None:
        workflow = (
            Path.cwd() / ".github" / "workflows" / "i18n-publish-existing.yml"
        ).read_text(encoding="utf-8")

        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("source_run_id:", workflow)
        self.assertIn("release_tag:", workflow)
        self.assertIn("default: zed-i18n-release-assets", workflow)
        self.assertIn("permissions:\n  contents: write\n  actions: read", workflow)
        self.assertIn("actions/download-artifact@37930b1c2abaa49bbe596cd826c3c89aef350131", workflow)
        self.assertIn("run-id: ${{ inputs.source_run_id }}", workflow)
        self.assertIn("name: ${{ inputs.artifact_name }}", workflow)
        self.assertIn("github-token: ${{ secrets.GITHUB_TOKEN }}", workflow)
        self.assertIn("sha256sum --check SHA256SUMS.txt", workflow)
        self.assertIn('gh release create "$RELEASE_TAG"', workflow)
        self.assertIn('gh release upload "$RELEASE_TAG" release-artifacts/* --repo "$GITHUB_REPOSITORY"', workflow)
        self.assertIn('gh release view "$RELEASE_TAG" --repo "$GITHUB_REPOSITORY" --json assets', workflow)

    def test_release_workflows_prefill_draft_notes_from_the_combined_artifact(self) -> None:
        release_workflow = (
            Path.cwd() / ".github" / "workflows" / "i18n-release.yml"
        ).read_text(encoding="utf-8")
        restore_workflow = (
            Path.cwd() / ".github" / "workflows" / "i18n-publish-existing.yml"
        ).read_text(encoding="utf-8")

        self.assertIn('repos/${GITHUB_REPOSITORY}/releases/latest', release_workflow)
        self.assertIn('PREVIOUS_TAG=""', release_workflow)
        self.assertIn("ci_release release-notes", release_workflow)
        self.assertIn("--output release-artifacts/release-notes.md", release_workflow)
        self.assertIn("mv release-artifacts/release-notes.md release-notes.md", release_workflow)
        self.assertIn("--notes-file release-notes.md", release_workflow)
        self.assertNotIn('--notes "Localized Zed build', release_workflow)
        self.assertIn("mv release-artifacts/release-notes.md release-notes.md", restore_workflow)
        self.assertIn("--notes-file release-notes.md", restore_workflow)
        self.assertNotIn('--notes "Localized Zed build restored', restore_workflow)

    def test_release_workflows_format_titles_from_release_revision(self) -> None:
        workflows = {
            name: (Path.cwd() / ".github" / "workflows" / name).read_text(encoding="utf-8")
            for name in ("i18n-release.yml", "i18n-publish-existing.yml")
        }

        for name, workflow in workflows.items():
            with self.subTest(workflow=name):
                self.assertIn('RELEASE_VERSION="${RELEASE_TAG%-i18n.*}"', workflow)
                self.assertIn('RELEASE_REVISION="${RELEASE_TAG##*-i18n.}"', workflow)
                self.assertIn('RELEASE_TITLE="Zed-i18n $RELEASE_VERSION"', workflow)
                self.assertIn('if [[ "$RELEASE_REVISION" != "1" ]]; then', workflow)
                self.assertIn(
                    'RELEASE_TITLE="${RELEASE_TITLE}-${RELEASE_REVISION}"', workflow
                )
                self.assertIn('--title "$RELEASE_TITLE"', workflow)
                self.assertNotIn('--title "$RELEASE_TAG"', workflow)

    def test_release_workflow_publishes_release_after_validating_assets(self) -> None:
        release_workflow = (
            Path.cwd() / ".github" / "workflows" / "i18n-release.yml"
        ).read_text(encoding="utf-8")
        restore_workflow = (
            Path.cwd() / ".github" / "workflows" / "i18n-publish-existing.yml"
        ).read_text(encoding="utf-8")

        publish_command = 'gh release edit "$RELEASE_TAG" --repo "$GITHUB_REPOSITORY" --draft=false'
        self.assertIn(publish_command, release_workflow)
        self.assertLess(
            release_workflow.index("All expected release assets are present."),
            release_workflow.index(publish_command),
        )
        self.assertNotIn("--draft=false", restore_workflow)
        for workflow in (release_workflow, restore_workflow):
            self.assertLess(workflow.index("sha256sum --check"), workflow.index("gh release upload"))
            self.assertIn(r'"\(.sha256)  \(.name)"', workflow)
            self.assertIn(r'"\(.digest)  \(.name)"', workflow)
            self.assertIn("sha256sum manifest.json SHA256SUMS.txt", workflow)
        self.assertEqual(release_workflow.count("ZED_I18N_SHARD_CHECKSUMS"), 3)
        self.assertLess(
            release_workflow.index("Verify downloaded shard checksums"),
            release_workflow.index("ci_release build-debs"),
        )

    def test_release_workflow_attests_release_artifacts(self) -> None:
        workflow = (Path.cwd() / ".github" / "workflows" / "i18n-release.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("attestations: write", workflow)
        self.assertIn("id-token: write", workflow)
        self.assertIn("actions/attest@281a49d4cbb0a72c9575a50d18f6deb515a11deb", workflow)
        self.assertIn("subject-path: release-artifacts/*", workflow)

    def test_github_rust_cache_env_writes_linux_paths(self) -> None:
        github_env = self.temp_root / "github-env.txt"
        github_path = self.temp_root / "github-path.txt"
        github_output = self.temp_root / "github-output.txt"
        runner_temp = self.temp_root / "runner-temp"
        cargo_home = runner_temp / "cargo-home"
        cargo_home_output = str(cargo_home).replace("\\", "/")

        with patch.dict(
            "os.environ",
            {
                "GITHUB_ENV": str(github_env),
                "GITHUB_PATH": str(github_path),
                "GITHUB_OUTPUT": str(github_output),
                "GITHUB_WORKSPACE": str(self.temp_root),
                "RUNNER_TEMP": str(runner_temp),
            },
            clear=True,
        ):
            configure_github_rust_cache_env(self.temp_root, "linux")

        self.assertIn(f"CARGO_HOME={cargo_home}", github_env.read_text(encoding="utf-8"))
        self.assertIn("CARGO_NET_GIT_FETCH_WITH_CLI=true", github_env.read_text(encoding="utf-8"))
        self.assertEqual(f"{cargo_home / 'bin'}\n", github_path.read_text(encoding="utf-8"))
        self.assertEqual(f"cargo-home={cargo_home_output}\n", github_output.read_text(encoding="utf-8"))

    def test_disk_summary_entries_use_nearest_existing_path(self) -> None:
        missing_target = self.temp_root / "missing" / "target"

        entries = disk_summary_entries(
            [
                ("workspace", self.temp_root),
                ("target", missing_target),
            ]
        )

        self.assertEqual([entry.label for entry in entries], ["workspace", "target"])
        self.assertEqual(entries[1].path, self.temp_root.resolve())
        self.assertGreater(entries[0].total_bytes, 0)
        self.assertGreater(entries[0].free_bytes, 0)

    def test_release_workflow_passes_metadata_filters_through_environment(self) -> None:
        workflow = (Path.cwd() / ".github" / "workflows" / "i18n-release.yml").read_text(
            encoding="utf-8"
        )
        metadata_step = workflow.split(
            "      - name: Generate manifest and checksums\n", 1
        )[1].split("\n      - name: Generate artifact attestation", 1)[0]

        self.assertIn("LANGUAGES: ${{ needs.prepare.outputs.languages }}", metadata_step)
        self.assertIn("PLATFORMS: ${{ inputs.platforms || 'all' }}", metadata_step)
        self.assertIn('--languages "$LANGUAGES"', metadata_step)
        self.assertIn('--platforms "$PLATFORMS"', metadata_step)
        self.assertNotIn('--languages "${{ needs.prepare.outputs.languages }}"', metadata_step)
        self.assertNotIn('--platforms "${{ inputs.platforms || \'all\' }}"', metadata_step)

    def test_release_workflow_configures_github_actions_rust_cache(self) -> None:
        workflow = (Path.cwd() / ".github" / "workflows" / "i18n-release.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("Configure Rust cache environment", workflow)
        self.assertIn('rust-cache-env --platform "${{ matrix.platform }}"', workflow)
        self.assertNotIn('rust-cache-env --platform "${{ matrix.platform }}" --arch', workflow)
        self.assertIn("Cache Rust dependencies", workflow)
        self.assertIn("uses: actions/cache@", workflow)
        self.assertIn("registry/cache", workflow)
        self.assertIn("git/db", workflow)
        self.assertNotIn("steps.rust-cache.outputs.cargo-home }}/bin", workflow)
        self.assertNotIn(".crates.toml", workflow)
        self.assertNotIn(".crates2.json", workflow)
        self.assertNotIn("registry/src", workflow)
        self.assertNotIn("git/checkouts", workflow)
        self.assertNotIn("target/sccache", workflow)
        self.assertNotIn("Configure Windows Cargo paths", workflow)
        self.assertNotIn("cargo-paths-posix", workflow)
        self.assertNotIn("cargo-paths-windows", workflow)
        self.assertIn(
            "hashFiles('.cache/zed/**/Cargo.lock', '.cache/zed/**/rust-toolchain.toml')",
            workflow,
        )
        self.assertIn(
            "key: zed-rust-deps-${{ runner.os }}-${{ matrix.platform }}-${{ matrix.arch }}-${{ hashFiles('.cache/zed/**/Cargo.lock', '.cache/zed/**/rust-toolchain.toml') }}",
            workflow,
        )
        self.assertIn(
            "zed-rust-deps-${{ runner.os }}-${{ matrix.platform }}-${{ matrix.arch }}-",
            workflow,
        )
        self.assertIn("zed-rust-deps-${{ runner.os }}-${{ matrix.platform }}-", workflow)
        self.assertNotIn(
            "zed-rust-deps-${{ runner.os }}-${{ matrix.platform }}-${{ needs.prepare.outputs.zed-version }}",
            workflow,
        )
        self.assertNotIn(
            "hashFiles('.cache/zed/**/Cargo.lock', '.cache/zed/**/rust-toolchain.toml', 'config/project.toml')",
            workflow,
        )
        self.assertNotIn("steps.rust-cache.outputs.cache-scope", workflow)
        self.assertNotIn("install-sccache", workflow)
        self.assertNotIn("github-script", workflow)
        self.assertNotIn("configure-sccache-gha", workflow)
        self.assertNotIn("SCCACHE_", workflow)
        self.assertNotIn("RUSTC_WRAPPER", workflow)
        self.assertNotIn("R2_ACCOUNT_ID", workflow)
        self.assertNotIn("R2_ACCESS_KEY_ID", workflow)

    def test_release_workflow_records_disk_space_and_cleans_linux_runners(self) -> None:
        workflow = (Path.cwd() / ".github" / "workflows" / "i18n-release.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("Record initial disk space", workflow)
        self.assertIn("disk-summary --label \"initial\"", workflow)
        self.assertIn("build-linux:", workflow)
        self.assertIn("Clean Linux runner disk", workflow)
        self.assertIn("sudo rm -rf /usr/local/lib/android", workflow)
        self.assertIn("sudo rm -rf /usr/share/dotnet", workflow)
        self.assertIn("Record disk space after Linux cleanup", workflow)
        self.assertIn("disk-summary --label \"after-linux-cleanup\"", workflow)

    def test_release_workflow_resolves_linux_builder_to_an_immutable_manifest(self) -> None:
        workflow = (Path.cwd() / ".github" / "workflows" / "i18n-release.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("linux-builder-image: ${{ steps.linux-builder.outputs.image }}", workflow)
        self.assertIn("linux-builder-digest: ${{ steps.linux-builder.outputs.digest }}", workflow)
        self.assertIn("Resolve Linux builder contract", workflow)
        self.assertIn("Resolve immutable Linux builder image", workflow)
        self.assertIn("tools.zed_i18n.linux_builder outputs", workflow)
        self.assertIn("docker buildx imagetools inspect", workflow)
        self.assertIn("--format '{{json .Manifest}}'", workflow)
        self.assertIn("tools.zed_i18n.linux_builder resolve-manifest", workflow)
        # `--format '{{.Name}}'` only echoes the requested reference, never a digest.
        self.assertNotIn("{{.Name}}", workflow)
        self.assertIn("docker login ghcr.io", workflow)
        self.assertIn("packages: read", workflow)

    def test_release_workflow_builds_linux_inside_the_validated_container(self) -> None:
        workflow = (Path.cwd() / ".github" / "workflows" / "i18n-release.yml").read_text(
            encoding="utf-8"
        ).replace("\r\n", "\n")
        linux_job = workflow.split("\n  build-linux:\n", 1)[1].split("\n  build-macos:\n", 1)[0]

        self.assertIn("Pull and validate Linux builder", linux_job)
        self.assertIn("docker login ghcr.io", linux_job)
        self.assertIn("docker pull \"$LINUX_BUILDER_IMAGE\"", linux_job)
        self.assertIn("docker image inspect", linux_job)
        self.assertIn("tools.zed_i18n.linux_builder validate-labels", linux_job)
        self.assertIn("Build and verify localized artifacts in container", linux_job)
        self.assertIn("docker run --rm", linux_job)
        self.assertIn('--user "$(id -u):$(id -g)"', linux_job)
        self.assertIn('--security-opt no-new-privileges', linux_job)
        self.assertIn('--cap-drop ALL', linux_job)
        self.assertIn('"$GITHUB_WORKSPACE:/workspace"', linux_job)
        self.assertIn('"${{ steps.rust-cache.outputs.cargo-home }}:/cargo-home"', linux_job)
        self.assertIn("/usr/local/bin/zed-i18n-run-linux-release", linux_job)
        self.assertNotIn("docker.sock", linux_job)
        self.assertNotIn("Setup Linux dependencies", linux_job)
        self.assertNotIn("./script/linux", linux_job)
        self.assertNotIn("./script/download-wasi-sdk", linux_job)
        self.assertNotIn("ci_release build-shard", linux_job)

    def test_release_workflow_cleans_only_macos_core_simulator(self) -> None:
        workflow = (Path.cwd() / ".github" / "workflows" / "i18n-release.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("Clean macOS CoreSimulator", workflow)
        self.assertIn("build-macos:", workflow)
        self.assertIn("sudo rm -rf /Library/Developer/CoreSimulator", workflow)
        self.assertNotIn("sudo rm -rf /opt/homebrew", workflow)
        self.assertNotIn("sudo rm -rf /Users/runner/hostedtoolcache", workflow)

    def test_release_workflow_keeps_single_language_shards_for_rollback_mode(self) -> None:
        # shard_size only matters in per-language rollback builds; universal
        # rows carry no languages.
        workflow = (Path.cwd() / ".github" / "workflows" / "i18n-release.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("SHARD_SIZE: ${{ inputs.shard_size || '1' }}", workflow)
        self.assertIn("name: Build Linux ${{ matrix.id }}", workflow)
        self.assertIn("name: Build macOS ${{ matrix.id }}", workflow)
        self.assertIn("name: Build Windows ${{ matrix.id }}", workflow)
        self.assertNotIn("SHARD_SIZE: ${{ inputs.shard_size || '4' }}", workflow)

    def test_release_workflow_splits_build_jobs_by_platform(self) -> None:
        workflow = (Path.cwd() / ".github" / "workflows" / "i18n-release.yml").read_text(
            encoding="utf-8"
        )
        workflow = workflow.replace("\r\n", "\n")

        self.assertIn("linux-matrix: ${{ steps.matrix.outputs.linux-matrix }}", workflow)
        self.assertIn("macos-matrix: ${{ steps.matrix.outputs.macos-matrix }}", workflow)
        self.assertIn("windows-matrix: ${{ steps.matrix.outputs.windows-matrix }}", workflow)
        self.assertIn("build-linux:", workflow)
        self.assertIn("build-macos:", workflow)
        self.assertIn("build-windows:", workflow)
        self.assertIn("matrix: ${{ fromJson(needs.prepare.outputs['linux-matrix']) }}", workflow)
        self.assertIn("matrix: ${{ fromJson(needs.prepare.outputs['macos-matrix']) }}", workflow)
        self.assertIn("matrix: ${{ fromJson(needs.prepare.outputs['windows-matrix']) }}", workflow)
        linux_job = workflow.split("\n  build-linux:\n", 1)[1].split("\n  build-macos:\n", 1)[0]
        macos_job = workflow.split("\n  build-macos:\n", 1)[1].split("\n  build-windows:\n", 1)[0]
        windows_job = workflow.split("\n  build-windows:\n", 1)[1].split("\n  package:\n", 1)[0]
        self.assertIn("max-parallel: 5", linux_job)
        self.assertIn("max-parallel: 5", macos_job)
        self.assertIn("max-parallel: 10", windows_job)
        package_job = workflow.split("\n  package:\n", 1)[1].split("\n  publish:\n", 1)[0]
        self.assertIn("- validate", package_job)
        self.assertIn("needs.validate.result == 'success'", package_job)
        self.assertIn("needs['build-linux'].result != 'failure'", workflow)
        self.assertIn("needs['build-macos'].result != 'failure'", workflow)
        self.assertIn("needs['build-windows'].result != 'failure'", workflow)
        self.assertNotIn("\n  build:\n", workflow)

    def test_release_workflow_pins_actions_to_full_commit_shas(self) -> None:
        workflow = (Path.cwd() / ".github" / "workflows" / "i18n-release.yml").read_text(
            encoding="utf-8"
        )

        self.assertNotRegex(workflow, r"uses:\s+[^#\n]+@v\d")
        self.assertIn("actions/checkout@de0fac2e4500dabe0009e67214ff5f5447ce83dd", workflow)
        self.assertIn("astral-sh/setup-uv@08807647e7069bb48b6ef5acd8ec9567f424441b", workflow)
        self.assertIn("actions/cache@27d5ce7f107fe9357f9df03efb73ab90386fccae", workflow)
        self.assertIn("actions/upload-artifact@043fb46d1a93c77aae656e7c1c64a875d1fc6a0a", workflow)

    def test_full_macos_bundle_retry_fallback_is_intentionally_disabled(self) -> None:
        # Keep the broad fallback dormant; targeted bundle-mac patches own known transients.
        self.assertEqual(MACOS_TRANSIENT_BUNDLE_ERRORS, ())

    def test_macos_bundle_does_not_retry_git_archive_failure_with_full_script(self) -> None:
        # This pins the dormant full-script fallback for a now-targeted git download transient.
        command = ["bash", "./script/bundle-mac", "aarch64-apple-darwin"]
        failure = subprocess.CalledProcessError(
            1,
            command,
            output="Downloading git binary\ntar: bin/git: Not found in archive\n",
        )

        with (
            patch(
                "tools.zed_i18n.ci_release.run_streaming_command",
                side_effect=failure,
            ) as run_command,
            patch("tools.zed_i18n.ci_release.cleanup_macos_bundle_retry_state") as cleanup,
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                run_bundle_command_with_retry(
                    "macos",
                    "aarch64-apple-darwin",
                    command,
                    self.temp_root,
                    {},
                )

        self.assertEqual(run_command.call_count, 1)
        cleanup.assert_not_called()

    def test_macos_bundle_does_not_retry_hdiutil_failure_with_full_script(self) -> None:
        # This pins the dormant full-script fallback for a now-targeted hdiutil transient.
        command = ["bash", "./script/bundle-mac", "aarch64-apple-darwin"]
        failure = subprocess.CalledProcessError(
            1,
            command,
            output="Creating final DMG\nhdiutil: create failed - Resource busy\n",
        )

        with (
            patch(
                "tools.zed_i18n.ci_release.run_streaming_command",
                side_effect=failure,
            ) as run_command,
            patch("tools.zed_i18n.ci_release.cleanup_macos_bundle_retry_state") as cleanup,
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                run_bundle_command_with_retry(
                    "macos",
                    "aarch64-apple-darwin",
                    command,
                    self.temp_root,
                    {},
                )

        self.assertEqual(run_command.call_count, 1)
        cleanup.assert_not_called()

    def test_macos_bundle_does_not_retry_generic_packaging_stage_marker(self) -> None:
        command = ["bash", "./script/bundle-mac", "aarch64-apple-darwin"]
        failure = subprocess.CalledProcessError(
            1,
            command,
            output="Creating application bundle\nsome transient packaging failure\n",
        )

        with (
            patch(
                "tools.zed_i18n.ci_release.run_streaming_command",
                side_effect=failure,
            ) as run_command,
            patch("tools.zed_i18n.ci_release.cleanup_macos_bundle_retry_state") as cleanup,
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                run_bundle_command_with_retry(
                    "macos",
                    "aarch64-apple-darwin",
                    command,
                    self.temp_root,
                    {},
                )

        self.assertEqual(run_command.call_count, 1)
        cleanup.assert_not_called()

    def test_macos_bundle_does_not_retry_other_failures(self) -> None:
        command = ["bash", "./script/bundle-mac", "aarch64-apple-darwin"]
        failure = subprocess.CalledProcessError(1, command, output="real compile error\n")

        with (
            patch(
                "tools.zed_i18n.ci_release.run_streaming_command",
                side_effect=failure,
            ) as run_command,
            patch("tools.zed_i18n.ci_release.cleanup_macos_bundle_retry_state") as cleanup,
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                run_bundle_command_with_retry(
                    "macos",
                    "aarch64-apple-darwin",
                    command,
                    self.temp_root,
                    {},
                )

        self.assertEqual(run_command.call_count, 1)
        cleanup.assert_not_called()

    def test_streaming_command_preserves_unicode_when_stdout_is_legacy_encoded(self) -> None:
        rocket = chr(0x1F680)

        class Process:
            stdout = iter([f"{rocket} Building installer\n"])

            def wait(self) -> int:
                return 0

        output = io.BytesIO()
        legacy_stdout = io.TextIOWrapper(output, encoding="cp1252")

        with (
            patch("tools.zed_i18n.ci_release.subprocess.Popen", return_value=Process()),
            patch("tools.zed_i18n.ci_release.sys.stdout", legacy_stdout),
        ):
            run_streaming_command(["bundle"], self.temp_root, {})

        legacy_stdout.flush()
        self.assertEqual(
            output.getvalue().decode("utf-8").replace("\r\n", "\n"),
            f"{rocket} Building installer\n",
        )

    def test_linux_remote_server_patch_preserves_sentry_upload_condition(self) -> None:
        script_dir = self.temp_root / "script"
        script_dir.mkdir(parents=True)
        script = script_dir / "bundle-linux"
        script.write_text(
            r'''if ! "$skip_sentry"; then
    for attempt in 1 2 3; do
        if sentry-cli debug-files upload --include-sources --wait -p zed -o zed-dev \
            "${target_dir}/${target_triple}"/release/zed \
            "${target_dir}/${remote_server_triple}"/release/remote-server; then
            break
        fi
        if [ "$attempt" -eq 3 ]; then
            exit 1
        fi
    done
fi
''',
            encoding="utf-8",
        )
        expected = r'''if ! "$skip_sentry"; then
    for attempt in 1 2 3; do
        if sentry-cli debug-files upload --include-sources --wait -p zed -o zed-dev \
            "${target_dir}/${target_triple}"/release/zed; then
            break
        fi
        if [ "$attempt" -eq 3 ]; then
            exit 1
        fi
    done
fi
'''

        patch_linux_remote_server_build(script)
        self.assertEqual(script.read_text(encoding="utf-8"), expected)
        patch_linux_remote_server_build(script)
        self.assertEqual(script.read_text(encoding="utf-8"), expected)

    def test_remote_server_patch_rejects_unrecognized_binary_steps(self) -> None:
        script_dir = self.temp_root / "script"
        script_dir.mkdir(parents=True)
        for platform, filename in (
            ("linux", "bundle-linux"),
            ("macos", "bundle-mac"),
            ("windows", "bundle-windows.ps1"),
        ):
            with self.subTest(platform=platform):
                script = script_dir / filename
                source = 'new_packaging_step "target/remote-server"\n'
                script.write_text(source, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "failed to remove"):
                    patch_remote_server_build(self.temp_root, platform)
                self.assertEqual(script.read_text(encoding="utf-8"), source)

    def test_patches_bundle_scripts_to_skip_remote_server_build(self) -> None:
        script_dir = self.temp_root / "script"
        script_dir.mkdir(parents=True)
        (script_dir / "bundle-linux").write_text(
            """
musl_triple=${target_triple%-gnu}-musl
remote_server_triple=${REMOTE_SERVER_TARGET:-"${musl_triple}"}
rustup_installed=false
if command -v rustup >/dev/null 2>&1; then
    rustup_installed=true
fi
if "$rustup_installed"; then
    rustup target add "$remote_server_triple"
fi
# Build remote_server in separate invocation to prevent feature unification from other crates
# from influencing dynamic libraries required by it.
if [[ "$remote_server_triple" == "$musl_triple" ]]; then
    export RUSTFLAGS="${RUSTFLAGS:-} -C target-feature=+crt-static"
    musl_cc_var="CC_$(echo "$remote_server_triple" | tr '-' '_')"
    export "$musl_cc_var"=musl-gcc
fi
cargo --config .cargo/bundle-config.toml build --release --target "${remote_server_triple}" --package remote_server
llvm-objcopy --only-keep-debug "${target_dir}/${remote_server_triple}/release/remote-server" "${target_dir}/${remote_server_triple}/release/remote-server.dbg"
llvm-objcopy --strip-debug --discard-all "${target_dir}/${remote_server_triple}/release/remote-server" "${temp_dir}/remote_server"
tar -czvf "${target_dir}/release/$archive" -C ${temp_dir} "zed$suffix.app"
gzip -f --stdout --best "${temp_dir}/remote_server" > "${target_dir}/zed-remote-server-linux-${arch}.gz"
""".lstrip(),
            encoding="utf-8",
        )
        (script_dir / "bundle-mac").write_text(
            """
zed_features=""
remote_server_features=""
if [[ "$debug" == true ]]; then
    zed_features="--features util/debug-embed"
    remote_server_features="--features debug-embed"
fi
cargo --config .cargo/bundle-config.toml build ${build_flag} ${zed_features} --package zed --package cli --target $target_triple
# Build remote_server in separate invocation to prevent feature unification from other crates
# from influencing dynamic libraries required by it.
cargo --config .cargo/bundle-config.toml build ${build_flag} ${remote_server_features} --package remote_server --target $target_triple
""" + MACOS_GIT_DOWNLOAD_FIXTURE + """

function sign_app_binaries() {
""" + MACOS_DMG_FIXTURE + """
}
function extract_debug_symbols() {
    if ! dsymutil --flat "target/${target_triple}/${target_dir}/remote-server" 2> target/dsymutil.log; then
        echo "dsymutil failed"
        cat target/dsymutil.log
        exit 1
    fi
}
strip -x "target/${target_triple}/${target_dir}/remote-server"
sign_binary "target/$target_triple/release/remote-server"
gzip -f --stdout --best target/$target_triple/release/remote-server > target/zed-remote-server-macos-$arch_suffix.gz
""".lstrip(),
            encoding="utf-8",
        )
        (script_dir / "bundle-windows.ps1").write_text(
            """
function BuildRemoteServer {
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

function ZipZedAndItsFriendsDebug {
    $items = @(
        ".\\$CargoOutDir\\auto_update_helper.pdb",
        ".\\$CargoOutDir\\remote_server.pdb"
    )
}

BuildZedAndItsFriends
BuildRemoteServer
ZipZedAndItsFriendsDebug
""".lstrip(),
            encoding="utf-8",
        )

        patch_remote_server_build(self.temp_root, "linux")
        patch_remote_server_build(self.temp_root, "macos")
        patch_remote_server_build(self.temp_root, "windows")

        linux = (script_dir / "bundle-linux").read_text(encoding="utf-8")
        macos = (script_dir / "bundle-mac").read_text(encoding="utf-8")
        windows = (script_dir / "bundle-windows.ps1").read_text(encoding="utf-8")
        self.assertNotIn("remote_server", linux)
        self.assertNotIn("remote-server", linux)
        self.assertNotIn("zed-remote-server-linux", linux)
        self.assertNotIn("remote_server", macos)
        self.assertNotIn("remote-server", macos)
        self.assertNotIn("zed-remote-server-macos", macos)
        self.assertIn('zed_features="--features util/debug-embed"', macos)
        self.assertIn("${zed_features} --package zed --package cli", macos)
        self.assertIn("function create_dmg_with_retry()", macos)
        self.assertIn("Retrying git binary download", macos)
        self.assertNotIn("BuildRemoteServer", windows)
        self.assertNotIn("--package remote_server", windows)
        self.assertNotIn("zed-remote-server-windows", windows)
        self.assertNotIn("remote_server.pdb", windows)
        self.assertIn('auto_update_helper.pdb"\n    )', windows)

    def test_patches_macos_bundle_script_to_retry_hdiutil_create_locally(self) -> None:
        script = self.temp_root / "bundle-mac"
        script.write_text(
            """
#!/usr/bin/env bash
set -euo pipefail
function sign_app_binaries() {
    echo "Creating final DMG at ${dmg_file_path} using ${dmg_source_directory}"
""" + MACOS_DMG_FIXTURE + """
}
""".lstrip(),
            encoding="utf-8",
        )

        patch_macos_dmg_create_transient_retries(script)

        patched = script.read_text(encoding="utf-8")
        self.assertIn("function create_dmg_with_retry()", patched)
        self.assertIn(
            'create_dmg_with_retry "${dmg_source_directory}" "${dmg_file_path}"',
            patched,
        )
        self.assertIn("for attempt in 1 2 3; do", patched)
        self.assertIn("hdiutil create", patched)
        self.assertNotIn("Resource busy", patched)
        self.assertIn('rm -f "${source_directory}/Applications"', patched)
        self.assertIn('rm -f "${source_directory}/Applications" || true', patched)
        self.assertIn('ln -s /Applications "${source_directory}/Applications"', patched)
        self.assertIn('rm -f "$file_path"', patched)
        self.assertIn('rm -f "$file_path" || true', patched)
        self.assertIn('awk -v target="$absolute_file_path"', patched)
        self.assertIn('hdiutil detach "$device" -force || true', patched)
        self.assertNotIn('rm -rf "$source_directory"', patched)
        self.assertEqual(
            patched.count('create_dmg_with_retry "${dmg_source_directory}" "${dmg_file_path}"'),
            1,
        )

    def test_macos_bundle_retry_patch_is_idempotent(self) -> None:
        script = self.temp_root / "bundle-mac"
        script.write_text(
            """
#!/usr/bin/env bash
set -euo pipefail
function sign_app_binaries() {
""" + MACOS_DMG_FIXTURE + """
}
""".lstrip(),
            encoding="utf-8",
        )

        patch_macos_dmg_create_transient_retries(script)
        once = script.read_text(encoding="utf-8")
        patch_macos_dmg_create_transient_retries(script)

        self.assertEqual(script.read_text(encoding="utf-8"), once)

    def test_macos_dmg_checks_licensed_image_and_retries_only_packaging(self) -> None:
        bash = shutil.which("bash") if os.name != "nt" else shutil.which(
            "bash.exe", path=str(Path(os.environ["ProgramFiles"]) / "Git" / "bin")
        )
        if not bash:
            self.skipTest("Bash is required for the macOS bundle harness")
        script = self.temp_root / "bundle-mac"
        # Run the patched shell with real hashing and stand-ins for macOS tools.
        script.write_text(r'''
set -euo pipefail
export PATH="/usr/bin:$PATH"
export TMPDIR="$PWD"
can_code_sign=false
if [[ "$scenario" == signed ]]; then
    can_code_sign=true
    xcode_bin_dir_path="$PWD"
    printf '#!/bin/sh\necho stapled >> "$2"\n' > stapler
    chmod +x stapler
fi
bundle_name="Zed i18n.app"
dmg_source_directory=stage
dmg_file_path=app.dmg
mkdir -p "stage/$bundle_name/Contents/MacOS"
for exe in zed cli git; do
    printf 'original' > "stage/$bundle_name/Contents/MacOS/$exe"
    chmod +x "stage/$bundle_name/Contents/MacOS/$exe"
done
function sleep() { :; }
function ln() { touch "$3"; }
function npm() { echo npm; }
function dmg-license() { echo licensed >> "$2"; }
function codesign() {
    echo "codesign ${!#}"
    [[ "$*" == *"--verify --deep --strict"* ]] || return 1
    if [[ "${!#}" == stage/* ]]; then [[ "$scenario" != source ]]; else [[ "$scenario" != signature ]]; fi
}
if ! command -v shasum >/dev/null; then
    function shasum() { shift 2; sha256sum "$@"; }
fi
function hdiutil() {
    case "$1" in
        create)
            echo created >> attempts
            [[ "$scenario" != create ]] || return 2
            echo image > "$dmg_file_path"
            ;;
        attach)
            [[ "$scenario" != mount ]] || return 1
            echo attached
            [[ "$*" == *-readonly* ]] && grep -q licensed "$dmg_file_path" || return 1
            if grep -q stapled "$dmg_file_path"; then echo "checked stapled image"; fi
            while [[ "$1" != -mountpoint ]]; do shift; done
            cp -R "stage/$bundle_name" "$2/"
            if [[ "$scenario" == corrupt || ( "$scenario" == transient && $(wc -l < attempts) -eq 1 ) ]]; then
                printf 'damaged!' > "$2/$bundle_name/Contents/MacOS/zed"
            fi
            ;;
        detach) echo detached; rm -r "$2/$bundle_name" ;;
        info) : ;;
        *) return 1 ;;
    esac
}
function sign_app_binaries() {
''' + MACOS_DMG_FIXTURE + r'''
}
sign_app_binaries
echo collected
''', encoding="utf-8")
        patch_macos_dmg_create_transient_retries(script)
        for scenario, attempts, mounts, success in (
            ("ok", 1, 1, True),
            ("signed", 1, 2, True),
            ("source", 0, 0, False),
            ("transient", 2, 2, True),
            ("corrupt", 3, 3, False),
            ("signature", 3, 3, False),
            ("create", 3, 0, False),
            ("mount", 3, 0, False),
        ):
            with self.subTest(scenario=scenario):
                folder = self.temp_root / scenario
                folder.mkdir()
                result = subprocess.run(
                    [bash, "-s"], input=script.read_text(encoding="utf-8"),
                    cwd=folder, env={**os.environ, "scenario": scenario},
                    capture_output=True, text=True, timeout=30,
                )
                log = result.stdout + result.stderr
                self.assertEqual(result.returncode == 0, success, log)
                self.assertEqual("collected" in log, success, log)
                count = folder / "attempts"
                self.assertEqual(len(count.read_text().splitlines()) if count.exists() else 0, attempts, log)
                self.assertEqual(log.count("attached"), mounts, log)
                self.assertEqual(log.count("detached"), mounts, log)
                self.assertEqual(log.count("npm"), int(attempts > 0), log)
                self.assertEqual("checked stapled image" in log, scenario == "signed", log)
                self.assertEqual(log.count("codesign stage/"), 1, log)
                self.assertEqual((folder / "app.dmg").exists(), success, log)
                self.assertFalse(list(folder.glob("tmp.*")), log)

    def test_macos_bundle_retry_patch_fails_when_hdiutil_target_changes(self) -> None:
        script = self.temp_root / "bundle-mac"
        script.write_text(
            """
function sign_app_binaries() {
    echo no dmg creation here
}
""".lstrip(),
            encoding="utf-8",
        )

        with self.assertRaisesRegex(ValueError, "hdiutil create"):
            patch_macos_dmg_create_transient_retries(script)

    def test_patches_macos_bundle_script_to_retry_git_download_locally(self) -> None:
        script = self.temp_root / "bundle-mac"
        script.write_text(
            MACOS_GIT_DOWNLOAD_FIXTURE,
            encoding="utf-8",
        )

        patch_macos_git_download_transient_retries(script)

        patched = script.read_text(encoding="utf-8")
        self.assertIn("for attempt in 1 2 3; do", patched)
        self.assertIn("Retrying git binary download", patched)
        download = 'curl --silent --fail --location --output "$archive" "$url"'
        verify = '[[ "$actual_sha256" != "$expected_sha256" ]]'
        unpack = 'tar -xvz -C "$temp_dir" -f "$archive" "$path_to_unpack"'
        self.assertLess(patched.index(download), patched.index(verify))
        self.assertLess(patched.index(verify), patched.index(unpack))
        self.assertIn('shasum --algorithm 256 "$archive"', patched)
        for digest in ("GIT_ARM64_SHA256", "GIT_X64_SHA256"):
            self.assertIn(f'"${digest}" bin/git ./git || rc=$?', patched)
        self.assertIn('mv "$temp_dir/$path_to_unpack" "$target_path" || rc=$?', patched)
        self.assertIn('rm -rf "$temp_dir"', patched)
        self.assertIn("local rc=0", patched)
        self.assertIn("|| rc=$?", patched)
        self.assertIn('if mv "${tmp_dir}/git" "${target_binary}"; then', patched)
        self.assertIn('rm -rf "$tmp_dir"', patched)
        self.assertIn('return "$rc"', patched)

    def test_macos_git_download_retry_patch_is_idempotent(self) -> None:
        script = self.temp_root / "bundle-mac"
        script.write_text(
            MACOS_GIT_DOWNLOAD_FIXTURE,
            encoding="utf-8",
        )

        patch_macos_git_download_transient_retries(script)
        once = script.read_text(encoding="utf-8")
        patch_macos_git_download_transient_retries(script)

        self.assertEqual(script.read_text(encoding="utf-8"), once)

    def test_macos_git_download_retry_patch_fails_when_target_changes(self) -> None:
        script = self.temp_root / "bundle-mac"
        script.write_text("function download_and_unpack() { echo changed; }\n", encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "download_and_unpack"):
            patch_macos_git_download_transient_retries(script)


if __name__ == "__main__":
    unittest.main()
