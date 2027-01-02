import os
import plistlib
import re
import shutil
import unittest
from pathlib import Path

from tools.zed_i18n.ci_release import patch_remote_server_build
from tools.zed_i18n.composite_messages import find_composite_message_matches
from tools.zed_i18n.config import (
    load_project_config,
    zed_checkout_path,
    zed_clean_extract_checkout_path,
)
from tools.zed_i18n.distribution import (
    apply_distribution_patches,
    load_distribution_config,
    patch_macos_bundle_localizations,
)


PATCH_TARGETS = (
    "crates/zed/src/main.rs",
    "crates/zed/src/zed.rs",
    "crates/release_channel/src/lib.rs",
    "crates/zed/Cargo.toml",
    "script/bundle-linux",
    "script/bundle-mac",
    "script/bundle-windows.ps1",
    "crates/windows_resources/src/windows_resources.rs",
    "crates/auto_update_helper/src/appx.rs",
    "crates/explorer_command/src/explorer_command.rs",
    "crates/zed/resources/windows/AppxManifest.xml.in",
    "crates/zed/resources/windows/zed.iss",
    "crates/auto_update/src/auto_update.rs",
    "crates/zed/src/zed/app_menus.rs",
    "crates/zed/resources/info/SupportedPlatforms.plist",
)


class ZedPatchContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path.cwd()
        self.require_contract = os.environ.get("ZED_I18N_REQUIRE_ZED_PATCH_CONTRACT") == "1"
        self.source_zed_root = self.resolve_source_zed_root()
        self.temp_root = self.root / "tests" / ".tmp" / self._testMethodName
        shutil.rmtree(self.temp_root, ignore_errors=True)
        self.zed_root = self.temp_root / "zed"
        self.copy_patch_targets()

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_root, ignore_errors=True)

    def resolve_source_zed_root(self) -> Path:
        override = os.environ.get("ZED_I18N_PATCH_CONTRACT_ZED_ROOT")
        if override:
            path = Path(override)
            if not path.is_absolute():
                path = self.root / path
        else:
            path = zed_checkout_path(self.root, load_project_config(self.root))

        if path.exists():
            return path
        if self.require_contract:
            self.fail(f"required Zed patch contract checkout does not exist: {path}")
        self.skipTest(f"Zed checkout not available for patch contract test: {path}")

    def resolve_clean_extract_zed_root(self) -> Path:
        override = os.environ.get("ZED_I18N_PATCH_CONTRACT_ZED_ROOT")
        if override:
            path = self.source_zed_root.with_name(f"{self.source_zed_root.name}-clean-extract")
        else:
            path = zed_clean_extract_checkout_path(self.root, load_project_config(self.root))

        if path.exists():
            return path
        if self.require_contract:
            self.fail(f"required clean extract Zed checkout does not exist: {path}")
        self.skipTest(f"Clean extract Zed checkout not available for composite contract: {path}")

    def copy_patch_targets(self) -> None:
        for relative in PATCH_TARGETS:
            source = self.source_zed_root / relative
            if not source.exists():
                message = f"required Zed patch target does not exist: {source}"
                if self.require_contract:
                    self.fail(message)
                self.skipTest(message)
            destination = self.zed_root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)

    def test_current_zed_checkout_accepts_release_patch_sequence(self) -> None:
        config = load_distribution_config(self.root / "config" / "distribution.toml")

        apply_distribution_patches(self.zed_root, config)
        for platform in ("linux", "macos", "windows"):
            patch_remote_server_build(self.zed_root, platform)
        apply_distribution_patches(self.zed_root, config)
        for platform in ("linux", "macos", "windows"):
            patch_remote_server_build(self.zed_root, platform)

        zed_rs = (self.zed_root / "crates/zed/src/zed.rs").read_text(encoding="utf-8")
        release_channel = (
            self.zed_root / "crates/release_channel/src/lib.rs"
        ).read_text(encoding="utf-8")
        zed_cargo_toml = (self.zed_root / "crates/zed/Cargo.toml").read_text(
            encoding="utf-8"
        )
        auto_update = (
            self.zed_root / "crates/auto_update/src/auto_update.rs"
        ).read_text(encoding="utf-8")
        explorer_command = (
            self.zed_root / "crates/explorer_command/src/explorer_command.rs"
        ).read_text(encoding="utf-8")
        appx = (self.zed_root / "crates/auto_update_helper/src/appx.rs").read_text(
            encoding="utf-8"
        )
        appx_manifest = (
            self.zed_root / "crates/zed/resources/windows/AppxManifest.xml.in"
        ).read_text(encoding="utf-8")
        bundle_linux = (self.zed_root / "script/bundle-linux").read_text(encoding="utf-8")
        bundle_macos = (self.zed_root / "script/bundle-mac").read_text(encoding="utf-8")
        bundle_windows = (
            self.zed_root / "script/bundle-windows.ps1"
        ).read_text(encoding="utf-8")

        self.assertIn("i18n_build: Option<SharedString>", zed_rs)
        self.assertIn('ReleaseChannel::Stable => "dev.zed-i18n.Zed"', release_channel)
        self.assertIn(f'ReleaseChannel::Stable => "{config.windows_app_user_id}"', release_channel)
        main = (self.zed_root / "crates/zed/src/main.rs").read_text(encoding="utf-8")
        self.assertIn(f'ReleaseChannel::Stable => "{config.product_name}"', main)
        self.assertIn("cx.set_app_identity(release_channel.app_id(), display_name);", main)
        self.assertIn('identifier = "dev.zed-i18n.Zed"', zed_cargo_toml)
        self.assertIn("get_i18n_release_asset", auto_update)
        self.assertIn(
            '"Software\\\\Classes\\\\ZedI18nContextMenu"',
            explorer_command,
        )
        self.assertIn('HSTRING::from("Open with Zed i18n")', explorer_command)
        # The installer registers and removes the package through the helper, so
        # both must use our package. The full name is also the one that earlier
        # zed-i18n installers registered.
        self.assertIn('Name="@PackageName@"', appx_manifest)
        self.assertIn('Version="1.0.0.0"', appx_manifest)
        self.assertIn("PackageName = $appUserId", bundle_windows)
        self.assertIn(f'$appUserId = "{config.windows_app_user_id}"', bundle_windows)
        self.assertIn(f'Some("stable") => "{config.windows_app_user_id}",', appx)
        self.assertNotIn('"ZedIndustries.Zed"', appx)
        self.assertIn('format!("{name}_1.0.0.0_neutral__japxn1gcva8rg")', appx)
        for stale in ("explorer_command_injector", "AppxFullName"):
            self.assertNotIn(stale, bundle_windows)
        self.assertNotIn("remote_server", bundle_linux)
        self.assertNotIn("remote-server", bundle_linux)
        self.assertEqual(bundle_linux.count('tar --compare -zf "${target_dir}/release/$archive"'), 1)
        self.assertLess(bundle_linux.index("tar -czvf"), bundle_linux.index("tar --compare"))
        self.assertNotIn("remote_server", bundle_macos)
        self.assertNotIn("remote-server", bundle_macos)
        self.assertNotIn("BuildRemoteServer", bundle_windows)
        self.assertNotIn("remote_server", bundle_windows)
        self.assertRegex(bundle_windows, r'auto_update_helper\.pdb"\r?\n\s*\)')
        self.assertIn("function create_dmg_with_retry()", bundle_macos)
        self.assertEqual(bundle_macos.count("function create_dmg_with_retry()"), 1)
        self.assertIn(
            'create_dmg_with_retry "${dmg_source_directory}" "${dmg_file_path}"',
            bundle_macos,
        )
        self.assertEqual(
            bundle_macos.count('create_dmg_with_retry "${dmg_source_directory}" "${dmg_file_path}"'),
            1,
        )
        self.assertIn("for attempt in 1 2 3; do", bundle_macos)
        self.assertIn('codesign --verify --deep --strict --verbose=2 "$original_app"', bundle_macos)
        self.assertIn('shasum -a 256 zed cli git', bundle_macos)
        self.assertEqual(bundle_macos.count("dmg-license script/terms/terms.json"), 1)
        self.assertIn('verify_dmg_payload "$file_path" "$bundle_name" "$expected"', bundle_macos)
        self.assertLess(
            bundle_macos.index('stapler" staple'),
            bundle_macos.index('verify_dmg_payload "$dmg_file_path"'),
        )
        self.assertIn('rm -f "${source_directory}/Applications"', bundle_macos)
        self.assertIn('rm -f "${source_directory}/Applications" || true', bundle_macos)
        self.assertIn('ln -s /Applications "${source_directory}/Applications"', bundle_macos)
        self.assertIn('rm -f "$file_path" || true', bundle_macos)
        self.assertIn('hdiutil detach "$device" -force || true', bundle_macos)
        self.assertIn("Retrying git binary download", bundle_macos)
        self.assertIn("|| rc=$?", bundle_macos)
        self.assertIn('if mv "${tmp_dir}/git" "${target_binary}"; then', bundle_macos)
        self.assertIn('rm -rf "$tmp_dir"', bundle_macos)

    def test_macos_info_plist_fragment_accepts_bundle_localizations(self) -> None:
        cargo_toml = (self.zed_root / "crates/zed/Cargo.toml").read_text(encoding="utf-8")
        self.assertIn('osx_info_plist_exts = ["resources/info/*"]', cargo_toml)

        patch_macos_bundle_localizations(self.zed_root, ["en-US", "ja-JP"])

        text = (
            self.zed_root / "crates/zed/resources/info/SupportedPlatforms.plist"
        ).read_text(encoding="utf-8")
        info = plistlib.loads(f'<plist version="1.0"><dict>{text}</dict></plist>'.encode())
        self.assertEqual(info["CFBundleLocalizations"], ["en-US", "ja-JP"])

    def test_universal_rewritten_checkout_accepts_distribution_patches(self) -> None:
        # In universal release builds `apply-universal` runs before the
        # distribution patches and rewrites the accepted "Zed Repository"
        # label into a runtime lookup; the help-menu patch must still land.
        config = load_distribution_config(self.root / "config" / "distribution.toml")
        app_menus_path = self.zed_root / "crates/zed/src/zed/app_menus.rs"
        text = app_menus_path.read_text(encoding="utf-8")
        pattern = re.compile(
            r'MenuItem::action\("((?:\\.|[^"\\])*)",\s*feedback::OpenZedRepo\)'
        )
        matches = list(pattern.finditer(text))
        self.assertEqual(len(matches), 1)
        match = matches[0]
        rewritten = (
            text[: match.start()]
            + "MenuItem::action(localization::localized_str!("
            + f'"{match.group(1)}"), feedback::OpenZedRepo)'
            + text[match.end() :]
        )
        app_menus_path.write_text(rewritten, encoding="utf-8")

        apply_distribution_patches(self.zed_root, config)
        apply_distribution_patches(self.zed_root, config)

        app_menus = app_menus_path.read_text(encoding="utf-8")
        self.assertIn("localization::localized_str!", app_menus)
        self.assertEqual(app_menus.count(config.publisher_url), 1)

    def test_clean_extract_checkout_matches_thread_view_composite_contracts(self) -> None:
        clean_extract_root = self.resolve_clean_extract_zed_root()
        relative_path = "crates/agent_ui/src/conversation_view/thread_view.rs"
        source = (clean_extract_root / relative_path).read_bytes()

        matches = find_composite_message_matches(source, relative_path)

        self.assertEqual(
            [match.rule.id for match in matches],
            ["agent.project_rules_count", "agent.used_tokens_count"],
        )
        completion_provider = (
            clean_extract_root / "crates/agent_ui/src/completion_provider.rs"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "pub(crate) fn pluralize(noun: &str, count: usize) -> String",
            completion_provider,
        )

    def test_clean_extract_checkout_matches_keybindings_composite_contract(self) -> None:
        relative_path = "crates/keymap_editor/src/keymap_editor.rs"
        source = (self.resolve_clean_extract_zed_root() / relative_path).read_bytes()
        matches = find_composite_message_matches(source, relative_path)
        self.assertEqual([match.rule.id for match in matches], ["keymap.matching_bindings_count"])
        self.assertEqual(matches[0].rule.visible_args, (1,))


if __name__ == "__main__":
    unittest.main()
