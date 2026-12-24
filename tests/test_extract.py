from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.zed_i18n.extract import extract_repository, extract_ui_strings_from_source


class ExtractTests(unittest.TestCase):
    def test_extracts_workspace_restore_error_messages(self) -> None:
        source = """
            fn restore_errors_message(count: usize) -> String {
                if count == 1 {
                    "Failed to restore 1 workspace. Check logs for details.".to_string()
                } else {
                    format!("Failed to restore {} workspaces. Check logs for details.", count)
                }
            }
        """
        occurrences = extract_ui_strings_from_source(source, "crates/zed/src/main.rs")
        self.assertCountEqual([entry.source for entry in occurrences], [
            "Failed to restore 1 workspace. Check logs for details.",
            "Failed to restore {} workspaces. Check logs for details.",
        ])

    def test_extracts_session_reference_in_markdown(self) -> None:
        source = """
            impl ToolCallContent {
                fn to_markdown(&self) -> String { format!("Session {}", self.session_id) }
            }
            impl Internal {
                fn to_markdown(&self) -> String { format!("Session {}", self.id) }
            }
        """
        occurrences = extract_ui_strings_from_source(source, "crates/acp_thread/src/acp_thread.rs")
        self.assertEqual([(entry.source, entry.line) for entry in occurrences], [("Session {}", 3)])

    def test_extracts_git_entry_menu_titles_from_their_constructor(self) -> None:
        source = """
            impl EntryMenuTitles {
                fn new(plural: bool) -> Self {
                    Self {
                        copy_path: if plural { "Copy Paths" } else { "Copy Path" },
                        view_file_history: if plural { "View File Histories" } else { "View File History" },
                    }
                }
            }
            impl Internal { fn new() -> &'static str { "Copy Paths" } }
        """
        occurrences = extract_ui_strings_from_source(source, "crates/git_ui/src/git_panel.rs")
        self.assertCountEqual(
            [entry.source for entry in occurrences],
            ["Copy Paths", "Copy Path", "View File Histories", "View File History"],
        )

    def test_extracts_native_open_dialog_button_labels(self) -> None:
        source = """
            fn prompt_for_open_path(mode: OpenPathPromptMode) {
                options.prompt = match mode {
                    SelectPath => None,
                    CurrentWindow => Some("Open in This Window"),
                    NewWindow => Some("Open in New Window"),
                }.map(SharedString::from);
            }
            fn internal() { let value = "Open in This Window"; }
        """
        occurrences = extract_ui_strings_from_source(source, "crates/workspace/src/workspace.rs")
        self.assertCountEqual(
            [(entry.source, entry.kind) for entry in occurrences],
            [("Open in This Window", "path_prompt"), ("Open in New Window", "path_prompt")],
        )

    def test_extracts_move_unit_schema_docs_without_implementation_comments(self) -> None:
        source = """
            /// Internal adapter.
            struct Adapter;
            enum MoveUnit {
                /// Default when `unit` is omitted.
                #[default]
                Cell,
                // Internal note.
                /// Jump to the first or last cell.
                Edge,
            }
        """
        entries = extract_ui_strings_from_source(
            source, "crates/tabular_data_preview/src/tabular_data_preview.rs",
        )
        self.assertCountEqual(
            [entry.source for entry in entries],
            ["Default when `unit` is omitted.", "Jump to the first or last cell."],
        )
        for entry in entries:
            self.assertEqual(entry.kind, "rust_doc_comment")
            self.assertEqual(source.encode()[entry.start_byte:entry.end_byte], entry.source.encode())

    def test_extracts_indirect_ui_literals_in_production_only(self) -> None:
        cases = [
            (
                "crates/agent_ui/src/thread_metadata_store.rs", "sync_session_title",
                'anyhow::anyhow!("Title saved in Zed. Could not connect to the agent: {error}"); '
                'anyhow::anyhow!("Title saved in Zed. The agent could not save it: {error:#}");',
                {"Title saved in Zed. Could not connect to the agent: {error}",
                 "Title saved in Zed. The agent could not save it: {error:#}"},
            ),
            (
                "crates/openai_subscribed/src/openai_subscribed.rs", "list_models",
                'anyhow!("ChatGPT models request failed (HTTP {status}): {}", body);',
                {"ChatGPT models request failed (HTTP {status}): {}"},
            ),
            (
                "crates/extension_host/src/wasm_host/wit/since_v0_8_0.rs", "npm_install_package",
                'let reason = format!("Install npm package {package_name}@{version}");',
                {"Install npm package {package_name}@{version}"},
            ),
            (
                "crates/project/src/agent_server_store.rs", "prepare_login_command",
                'let bill = ResourceExecutionBill { reasoning: vec!["Run the agent\'s terminal login command".into()] };',
                {"Run the agent's terminal login command"},
            ),
            (
                "crates/git_ui/src/solo_diff_view.rs", "diff_base_label",
                'match base { Head => "Uncommitted", Index => "Unstaged", Staged => "Staged" }',
                {"Uncommitted", "Unstaged", "Staged"},
            ),
            (
                "crates/settings_profile_selector/src/settings_profile_selector.rs", "display_name",
                'profile.name().unwrap_or("Disabled").to_owned()',
                {"Disabled"},
            ),
            (
                "crates/dap/src/transport.rs", "read_tcp_proxy_startup",
                'bail!("TCP debug adapter proxy exited before reporting startup");',
                {"TCP debug adapter proxy exited before reporting startup"},
            ),
            (
                "crates/project/src/git_store.rs", "get_permalink_to_line",
                'return Task::ready(Err(anyhow!("no permalink available")));',
                {"no permalink available"},
            ),
            (
                "crates/agent_ui/src/config_options.rs", "render",
                'let (action, value) = if current { ("Disable", "On") } else { ("Enable", "Off") };',
                {"Enable", "Disable", "On", "Off"},
            ),
            (
                "crates/agent_ui/src/conversation_view/thread_view.rs", "render_response_speed_picker",
                'let row = (Speed::Fast, "Fast", "Faster Responses  •  Higher Usage");',
                {"Fast", "Faster Responses  •  Higher Usage"},
            ),
            (
                "crates/sidebar/src/sidebar.rs", "render_new_thread_button",
                'let label = name.map_or_else(|| "Create New Worktree…".to_string(), '
                '|name| format!("Create New Worktree in {}…", name));',
                {"Create New Worktree…", "Create New Worktree in {}…"},
            ),
            (
                "crates/agent_ui/src/conversation_view/subagent_card.rs", "from_reported_state",
                'let errors = (Some("The subagent reached its token limit.".into()), '
                'Some("The subagent reached its limit of model requests.".into()), '
                'Some("The subagent\'s model refused to continue.".into()));',
                {"The subagent reached its token limit.",
                 "The subagent reached its limit of model requests.",
                 "The subagent's model refused to continue."},
            ),
            (
                "crates/agent_ui/src/conversation_view/thread_view.rs", "subagent_label",
                'thread.title().unwrap_or_else(|| "Subagent".into());',
                {"Subagent"},
            ),
            (
                "crates/agent_ui/src/conversation_view/thread_view.rs", "session_participant_label",
                'Some(if is_parent { "Main Agent".into() } else { subagent_label(thread) });',
                {"Main Agent"},
            ),
            (
                "crates/git_ui_core/src/notifications.rs", "git_error_toast_title",
                'if rejected { "Push rejected: fetch and integrate remote changes before pushing again".into() } '
                'else { format!("git {action} failed").into() }',
                {"Push rejected: fetch and integrate remote changes before pushing again", "git {action} failed"},
            ),
            (
                "crates/project_panel/src/project_panel.rs", "explain_move_error",
                'err.context(format!("Failed to move `{from}` to `{to}`. A file or folder already exists there."));',
                {"Failed to move `{from}` to `{to}`. A file or folder already exists there."},
            ),
            (
                "crates/agent/src/agent.rs", "build_available_commands_for_project",
                'acp_v2::Command::new(COMPACT_COMMAND_NAME, "Summarize the conversation so far to free up context");',
                {"Summarize the conversation so far to free up context"},
            ),
        ]
        for path, function, body, expected in cases:
            with self.subTest(path=path, function=function):
                logs = " ".join(f'log::warn!("{message}");' for message in sorted(expected))
                source = (
                    f"fn {function}() {{ {body} {logs} }}\n"
                    f"fn diagnostic() {{ {body} }}\n"
                    f"#[cfg(test)] mod tests {{ fn {function}() {{ {body} }} }}\n"
                )
                occurrences = extract_ui_strings_from_source(source, relative_path=path)
                self.assertEqual({o.source for o in occurrences}, expected)
                self.assertEqual(len(occurrences), len(expected))
                self.assertEqual({o.line for o in occurrences}, {1})
                for occurrence in occurrences:
                    literal = source.encode()[occurrence.start_byte:occurrence.end_byte]
                    self.assertEqual(literal.decode(), f'"{occurrence.source}"')

    def test_resource_approval_spans_preserve_spaces_and_exclude_command_code(self) -> None:
        source = """
            impl ResourceCommand {
                pub fn description(&self) -> PermissionDescription {
                    PermissionDescription::default()
                        .emphasis("validate the bundled npm runtime")
                        .text(" with ")
                        .code(format!("{} {} --version", node, npm))
                        .text(" in ").code("run npm")
                }
            }
            impl Other {
                fn description(&self) { self.text(" with "); }
            }
        """
        entries = extract_ui_strings_from_source(source, "crates/managed_resources/src/commands.rs")
        self.assertCountEqual(
            [entry.source for entry in entries],
            ["validate the bundled npm runtime", " with ", " in "],
        )

    def test_extracts_v1_25_ui_errors_only_in_production_functions(self) -> None:
        cases = [
            (
                "crates/agent_ui/src/conversation_view.rs",
                ["handle_thread_event"],
                'let error = anyhow!("Agent stopped because of an error");',
                {"Agent stopped because of an error"},
            ),
            (
                "crates/agent/src/agent.rs",
                ["send"],
                'anyhow!("Native agent stopped with an error"); '
                'anyhow::bail!("Native subagent returned an unsupported stop reason"); '
                'anyhow!("Subagent connection is not native");',
                {"Native agent stopped with an error", "Native subagent returned an unsupported stop reason", "Subagent connection is not native"},
            ),
            (
                "crates/agent/src/thread.rs",
                ["push_acp_agent_block", "validate_content_block", "from_content_block"],
                'anyhow::bail!("Native agent does not support this embedded resource variant"); '
                'anyhow::bail!("Native agent does not support this content block variant");',
                {
                    "Native agent does not support this embedded resource variant",
                    "Native agent does not support this content block variant",
                },
            ),
            (
                "crates/language_models/src/provider/bedrock.rs",
                ["into_bedrock"],
                'anyhow::bail!("{} does not support forced tool use", model.request_id);',
                {"{} does not support forced tool use"},
            ),
            (
                "crates/remote/src/transport/ssh.rs",
                ["parse_posix"],
                'fields.next().context("Missing remote shell")?; '
                'fields.next().context("Missing remote platform")?; '
                'fields.next().context("Missing remote OS version")?; '
                'fields.next().context("Missing remote OS version exit status")?;',
                {
                    "Missing remote shell", "Missing remote platform",
                    "Missing remote OS version", "Missing remote OS version exit status",
                },
            ),
            (
                "crates/remote/src/transport/ssh.rs",
                ["parse_windows"],
                'fields.next().context("Missing remote shell")?; '
                'fields.next().context("Missing remote Windows architecture")?; '
                'fields.next().context("Missing remote OS version")?; '
                'fields.next().context("Missing remote OS version exit status")?; '
                'anyhow::bail!("Prebuilt remote servers are not yet available for windows-{architecture}. See https://zed.dev/docs/remote-development");',
                {
                    "Missing remote shell", "Missing remote Windows architecture",
                    "Missing remote OS version", "Missing remote OS version exit status",
                    "Prebuilt remote servers are not yet available for windows-{architecture}. See https://zed.dev/docs/remote-development",
                },
            ),
            (
                "crates/remote/src/transport/ssh.rs",
                ["probe_environment_posix"],
                'output.context("determining remote environment")?;',
                {"determining remote environment"},
            ),
        ]
        for path, functions, body, expected in cases:
            for function in functions:
                with self.subTest(path=path, function=function):
                    logs = " ".join(f'log::warn!("{message}");' for message in sorted(expected))
                    source = (
                        f"fn {function}() {{ {body} {logs} }}\n"
                        f"fn diagnostic() {{ {body} }}\n"
                        f"#[cfg(test)] mod tests {{ fn {function}() {{ {body} }} }}\n"
                        f"#[gpui::test] fn {function}() {{ {body} }}\n"
                    )
                    occurrences = extract_ui_strings_from_source(source, relative_path=path)
                    self.assertEqual({o.source for o in occurrences}, expected)
                    self.assertEqual(len(occurrences), len(expected))
                    self.assertEqual({o.line for o in occurrences}, {1})
                    for occurrence in occurrences:
                        literal = source.encode()[occurrence.start_byte:occurrence.end_byte]
                        self.assertEqual(literal.decode(), f'"{occurrence.source}"')
                    self.assertEqual(
                        extract_ui_strings_from_source(source, relative_path="crates/protocol/src/lib.rs"),
                        [],
                    )

    def test_extracts_v1_26_indirect_ui_values(self) -> None:
        cases = [
            (
                "crates/agent_ui/src/conversation_view.rs", "initial_state",
                'Task::ready(Err(anyhow!("Reconnecting requires full history replay. Saved input has been kept.")));',
                {"Reconnecting requires full history replay. Saved input has been kept."},
            ),
            (
                "crates/agent_ui/src/conversation_view.rs", "handle_thread_event",
                'LoadError::Other("Agent connection lost. Reconnect to restore the conversation.".into());',
                {"Agent connection lost. Reconnect to restore the conversation."},
            ),
            (
                "crates/agent_ui/src/conversation_view.rs", "authentication_failed",
                'let description = format!("Sign-in did not complete: {message}").into();',
                {"Sign-in did not complete: {message}"},
            ),
            (
                "crates/agent_ui/src/conversation_view.rs", "copy_saved_input_button",
                'LoadError::Other(format!("Failed to copy saved input: {error}").into());',
                {"Failed to copy saved input: {error}"},
            ),
            (
                "crates/agent_ui/src/conversation_view/thread_view.rs", "render_recoverable_submissions",
                'match receipt { Some(_) => ("Connection lost".into(), Some("The agent accepted this message, then the connection was lost.".into()), true), '
                'None => ("Connection lost".into(), Some("The agent may already have acted on this message. Sending it again could run the same work twice.".into()), true) };',
                {"Connection lost", "The agent accepted this message, then the connection was lost.", "The agent may already have acted on this message. Sending it again could run the same work twice."},
            ),
            (
                "crates/agent_servers/src/acp/v2.rs", "apply_new_session_defaults",
                'let detail = format!("Failed to apply default config option {config_id}"); '
                'thread.push_notice("Saved config default was not applied".into(), detail);',
                {"Failed to apply default config option {config_id}", "Saved config default was not applied"},
            ),
            (
                "crates/acp_thread/src/acp_thread.rs", "reject_agent_owned_submission",
                'Err(anyhow!("The agent owns this session, so it does not accept prompts"));',
                {"The agent owns this session, so it does not accept prompts"},
            ),
            (
                "crates/project/src/project.rs", "load_debugger_hover_children",
                'Task::ready(Err(anyhow!("debug session is no longer available")));',
                {"debug session is no longer available"},
            ),
            (
                "crates/dap_adapters/src/javascript.rs", "install_dwarf_debugging",
                'delegate.output_to_console(format!("Installing {} for WebAssembly debugging...", package));',
                {"Installing {} for WebAssembly debugging..."},
            ),
            (
                "crates/dap_adapters/src/javascript.rs", "get_binary",
                'delegate.output_to_console(format!("Failed to install {}: {error:#}", package)); '
                'log::error!("failed to install {}: {error:#}", package);',
                {"Failed to install {}: {error:#}"},
            ),
            (
                "crates/agent_ui/src/conversation_view/subagent_card.rs", "title",
                'match status { Canceled => "Subagent Canceled".into(), Failed => "Subagent Failed".into(), _ => "Spawning Agent…".into() }',
                {"Subagent Canceled", "Subagent Failed", "Spawning Agent…"},
            ),
            (
                "crates/editor/src/debugger_hover.rs", "add_watch",
                'self.operation_error = Some("The debug session is no longer paused here".into()); '
                'result.err().map(|error| format!("Could not add watch: {error}"));',
                {"The debug session is no longer paused here", "Could not add watch: {error}"},
            ),
            (
                "crates/editor/src/debugger_hover.rs", "load_children",
                'Err(anyhow!("project is no longer available").to_string());',
                {"project is no longer available"},
            ),
            (
                "crates/editor/src/debugger_hover.rs", "render_entries",
                'entries.push(self.render_status_row("Loading…", depth + 1, cx));',
                {"Loading…"},
            ),
            (
                "crates/workspace/src/security_modal.rs", "validate_trust_scope",
                'return Err("Home directory not available".into());',
                {"Home directory not available"},
            ),
            (
                "crates/opencode/src/catalog.rs", "parse_model_catalog",
                'catalog.ok_or_else(|| anyhow!("OpenCode catalog is missing {provider_key}"))?; '
                'bail!("OpenCode model metadata did not contain any compatible models");',
                {"OpenCode catalog is missing {provider_key}", "OpenCode model metadata did not contain any compatible models"},
            ),
        ]
        for path, function, body, expected in cases:
            with self.subTest(path=path, function=function):
                logs = " ".join(f'log::warn!("{message}");' for message in sorted(expected))
                source = (
                    f"fn {function}() {{ {body} {logs} }}\n"
                    f"fn diagnostic() {{ {body} }}\n"
                    f"#[cfg(test)] mod tests {{ fn {function}() {{ {body} }} }}\n"
                )
                occurrences = extract_ui_strings_from_source(source, relative_path=path)
                self.assertEqual({o.source for o in occurrences}, expected)
                self.assertEqual(len(occurrences), len(expected))
                self.assertEqual({o.line for o in occurrences}, {1})
                for occurrence in occurrences:
                    literal = source.encode()[occurrence.start_byte:occurrence.end_byte]
                    self.assertEqual(literal.decode(), f'"{occurrence.source}"')

    def test_extracts_v1_26_git_discard_scopes_and_prompt_fragments(self) -> None:
        source = '''fn revert_entries() {
    let changes = if unstaged { "unstaged changes" } else { "changes" };
    let (message, confirm_text) = if deleted {
        (
            "Are you sure you want to restore ".to_string(),
            "Restore File",
        )
    } else {
        (format!("Are you sure you want to discard {changes} to "), "Discard Changes")
    };
    let prompts = (
        format!("Discard {changes} to {tracked_count} files?"),
        format!(
            "Discard {changes} to {tracked_count} files and trash {untracked_count} files?"
        ),
    );
}'''
        occurrences = extract_ui_strings_from_source(
            source, relative_path="crates/git_ui/src/git_panel.rs"
        )
        expected = {
            "changes", "unstaged changes", "Are you sure you want to restore ",
            "Restore File", "Are you sure you want to discard {changes} to ",
            "Discard Changes", "Discard {changes} to {tracked_count} files?",
            "Discard {changes} to {tracked_count} files and trash {untracked_count} files?",
        }
        self.assertEqual({o.source for o in occurrences}, expected)
        self.assertEqual(len(occurrences), len(expected))
        for occurrence in occurrences:
            literal = source.encode()[occurrence.start_byte:occurrence.end_byte]
            self.assertEqual(literal.decode(), f'"{occurrence.source}"')

    def test_extracts_acp_v1_prompt_validation_error_only_in_production_function(self) -> None:
        message = "This prompt contains content not supported by ACP v1"
        source = f'''pub fn validate_prompt_content_for_v1() {{ bail!("{message}"); }}
fn diagnostic() {{ log::info!("{message}"); }}
#[cfg(test)] mod tests {{
    fn validate_prompt_content_for_v1() {{ assert_eq!(error, "{message}"); }}
}}
'''
        occurrences = extract_ui_strings_from_source(
            source, relative_path="crates/acp_thread/src/content.rs"
        )
        self.assertEqual([o.source for o in occurrences], [message])
        self.assertEqual(occurrences[0].kind, "thread_error_message")
        self.assertEqual(occurrences[0].line, 1)

    def test_extracts_notification_secondary_menu_label_only(self) -> None:
        source = '''fn render() {
    notification("notification-id", cx)
        .secondary_menu_entry("Disable Suggestions", |_, cx| {
            log::info!("disable-suggestions-action");
        });
}'''
        occurrences = extract_ui_strings_from_source(
            source, relative_path="crates/extensions_ui/src/extension_suggestions.rs"
        )
        menu_labels = [o for o in occurrences if o.call == "secondary_menu_entry"]
        self.assertEqual([o.source for o in menu_labels], ["Disable Suggestions"])
        self.assertNotIn("disable-suggestions-action", {o.source for o in occurrences})
        self.assertEqual({o.source for o in occurrences}, {"Disable Suggestions"})

    def test_extracts_markdown_preview_tab_context_menu(self) -> None:
        source = '''fn tab_extra_context_menu_actions() -> Vec<(SharedString, Box<dyn Action>)> {
    vec![("Show Source".into(), Box::new(CloseAndReturnToEditor))]
}
#[cfg(test)] mod tests {
    fn open_preview_url() {
        open_url(
            "notes.md:5:3".into(),
            "tel:123".into(),
        );
    }
}'''
        occurrences = extract_ui_strings_from_source(
            source, relative_path="crates/markdown_preview/src/markdown_preview_view.rs"
        )
        self.assertEqual([o.source for o in occurrences], ["Show Source"])

    def test_extracts_v1_28_indirect_ui_values(self) -> None:
        cases = [
            ("crates/agent_ui/src/conversation_view/thread_view.rs", "render_recoverable_submissions", 'let status = ("Waiting…".into(), Some("The agent accepted this message but hasn\'t shown it yet.".into())); let cancelled = "Cancelled";', {"Waiting…", "The agent accepted this message but hasn't shown it yet.", "Cancelled"}),
            ("crates/agent_ui/src/ui/terminal_tool_header.rs", "new", 'Self { stop_description: "Also possible by placing your cursor inside the terminal and using regular terminal bindings.".into() }', {"Also possible by placing your cursor inside the terminal and using regular terminal bindings."}),
            ("crates/settings_ui/src/pages/skill_creator.rs", "write_skill_to_worktree", 'anyhow::bail!("You can\'t create skills in a project someone shared with you.");', {"You can't create skills in a project someone shared with you."}),
            ("crates/workspace/src/security_modal.rs", "validate_trust_scope", 'anyhow::bail!("Path must be relative to the home directory");', {"Path must be relative to the home directory"}),
            ("crates/agent/src/agent.rs", "send", 'let error = "The subagent stopped without a reason";', {"The subagent stopped without a reason"}),
            ("crates/acp_thread/src/acp_thread.rs", "cancel_tool_call", 'anyhow!("Unknown tool call"); anyhow!("This tool call cannot be stopped");', {"Unknown tool call", "This tool call cannot be stopped"}),
            ("crates/acp_thread/src/acp_thread.rs", "cancel_terminal", 'anyhow!("This terminal cannot be stopped");', {"This terminal cannot be stopped"}),
            ("crates/acp_thread/src/connection.rs", "cancel_tool_call", 'anyhow::anyhow!("Cancelling tool calls is not supported");', {"Cancelling tool calls is not supported"}),
            ("crates/acp_thread/src/connection.rs", "cancel_terminal", 'anyhow::anyhow!("Cancelling terminals is not supported");', {"Cancelling terminals is not supported"}),
        ]
        for path, function, body, expected in cases:
            with self.subTest(path=path, function=function):
                source = f"fn {function}() {{ {body} }}"
                occurrences = extract_ui_strings_from_source(source, relative_path=path)
                self.assertEqual({o.source for o in occurrences}, expected)
                self.assertEqual(len(occurrences), len(expected))
                for occurrence in occurrences:
                    self.assertEqual(source.encode()[occurrence.start_byte:occurrence.end_byte].decode(), f'"{occurrence.source}"')
                self.assertEqual(extract_ui_strings_from_source(source, relative_path="crates/protocol/src/lib.rs"), [])
                self.assertEqual(extract_ui_strings_from_source(f"#[cfg(test)] mod tests {{ {source} }}", relative_path=path), [])

    def test_extracts_v1_28_ui_helper_arguments_in_their_source_paths(self) -> None:
        cases = [
            ("crates/search/src/project_search.rs", 'render_landing_action_button("search-id", "Search in Open Buffers", icon, action, focus, cx, handler);', "Search in Open Buffers"),
            ("crates/agent_ui/src/conversation_view/thread_view.rs", 'header.stop_description("Asks the agent to stop this process. Its output stays here.");', "Asks the agent to stop this process. Its output stays here."),
        ]
        for path, body, expected in cases:
            with self.subTest(path=path):
                source = f"fn render() {{ {body} }}"
                occurrences = extract_ui_strings_from_source(source, relative_path=path)
                self.assertEqual([o.source for o in occurrences], [expected])
                self.assertEqual(extract_ui_strings_from_source(source, relative_path="crates/protocol/src/lib.rs"), [])

    def test_extracts_agent_registry_page_strings(self) -> None:
        path = "crates/agent_ui/src/agent_registry_ui.rs"
        source = '''const TITLE: &str = "ACP Registry";

impl AgentRegistryPage {
    fn render_empty_state(&self, cx: &Context<Self>) -> Div {
        let message = if store.is_fetching() {
            "Loading registry..."
        } else {
            match (self.filter, searching) {
                (RegistryFilter::All, false) => "No agents available.",
                (RegistryFilter::Installed, true) => "No installed agents match your search.",
            }
        };
        registry::empty_state(message, error, on_retry)
    }

    fn registry_card(agent: &RegistryAgent, cx: &App) -> RegistryCard {
        let links = [
            ("repo", IconName::Github, "Visit Agent Repository", agent.repository()),
            ("website", IconName::Link, "Visit Agent Website", agent.website()),
        ];
        RegistryCard {
            id: id.0.clone(),
            warning: (!agent.supports_current_platform())
                .then_some("Not supported on this platform"),
        }
    }

    fn telemetry_event_text(&self) -> Option<&'static str> {
        Some("ACP Registry Page Opened")
    }
}

#[cfg(test)]
mod tests {
    #[gpui::test]
    fn registry_card() {
        assert_eq!(tooltip, "Visit Agent Website");
    }
}
'''
        occurrences = extract_ui_strings_from_source(source, relative_path=path)
        self.assertCountEqual(
            [(o.source, o.kind) for o in occurrences],
            [
                ("ACP Registry", "headline"),
                ("Loading registry...", "empty_state"),
                ("No agents available.", "empty_state"),
                ("No installed agents match your search.", "empty_state"),
                ("Visit Agent Repository", "tooltip"),
                ("Visit Agent Website", "tooltip"),
                ("Not supported on this platform", "label"),
            ],
        )

    def test_extracts_registry_filter_buttons(self) -> None:
        source = '''impl RegistryFilter {
    pub fn buttons<V: 'static>(self, cx: &Context<V>) -> Div {
        let buttons = [
            (Self::All, "All"),
            (Self::Installed, "Installed"),
            (Self::NotInstalled, "Not Installed"),
        ];
        ToggleButtonGroup::single_row("registry-filter-buttons", buttons)
    }
}
'''
        occurrences = extract_ui_strings_from_source(
            source, relative_path="crates/agent_ui/src/ui/registry.rs"
        )
        self.assertEqual(
            [(o.source, o.kind) for o in occurrences],
            [("All", "toggle_button"), ("Installed", "toggle_button"), ("Not Installed", "toggle_button")],
        )

    def test_extracts_agent_install_status_and_update_helper_error(self) -> None:
        status = extract_ui_strings_from_source(
            'fn get_command() { tx.send(Some(format!("Installing {version}…"))).ok(); }',
            relative_path="crates/project/src/agent_server_store.rs",
        )
        self.assertEqual(
            [(o.source, o.kind) for o in status], [("Installing {version}…", "loading_label")]
        )
        source = '''fn main() {
    log::error!("Zed update failed: {error:?}");
    dialog::show_error(format!("Error: {error:?}"));
}
'''
        helper = extract_ui_strings_from_source(
            source, relative_path="crates/auto_update_helper/src/auto_update_helper.rs"
        )
        self.assertEqual(
            [(o.source, o.kind) for o in helper], [("Error: {error:?}", "error_prompt")]
        )

    def test_extracts_pending_bindings_header_constant(self) -> None:
        source = '''const HEADER_LABEL: &str = "is waiting for more keys…";
const INTERNAL_ID: &str = "pending-bindings";
'''
        occurrences = extract_ui_strings_from_source(
            source, relative_path="crates/which_key/src/pending_bindings.rs"
        )
        self.assertEqual([o.source for o in occurrences], ["is waiting for more keys…"])
        occurrence = occurrences[0]
        self.assertEqual(
            source.encode()[occurrence.start_byte:occurrence.end_byte].decode(),
            '"is waiting for more keys…"',
        )
        self.assertEqual(
            extract_ui_strings_from_source(source, relative_path="crates/protocol/src/lib.rs"),
            [],
        )

    def test_extracts_v1_23_function_scoped_ui_values(self) -> None:
        cases = [
            ("crates/agent_ui/src/conversation_view.rs", "plan_summary_label", 'if done { "All Done".to_owned() } else { format!("{entry_count} Tasks") }', {"All Done", "{entry_count} Tasks"}),
            ("crates/agent_ui/src/conversation_view/thread_view.rs", "submission_text_parts", 'match block { Image => "[Image attachment]", _ => "[Unsupported attachment]" }', {"[Image attachment]", "[Unsupported attachment]"}),
            ("crates/agent_ui/src/conversation_view/thread_view.rs", "render_recoverable_submissions", 'match state { Pending => ("Sending…".into(), None, false), Failed => ("Failed".into(), Some(error.into()), true) }', {"Sending…", "Failed"}),
            ("crates/agent_ui/src/message_editor.rs", "set_source_message", r'let value = "\n[Unsupported message content — this message cannot be edited or resent]";', {"\n[Unsupported message content — this message cannot be edited or resent]"}),
            ("crates/acp_thread/src/acp_thread.rs", "unsupported", 'match content { Audio => "Audio content is not supported.", _ => "Unknown content type is not supported." }', {"Audio content is not supported.", "Unknown content type is not supported."}),
            ("crates/acp_thread/src/diff.rs", "diff_change_label", 'match op { Move => format!("Moved {} → {}", old, new), _ => "Unsupported file operation".to_owned() }', {"Moved {} → {}", "Unsupported file operation"}),
            ("crates/git_ui/src/git_panel.rs", "revert_entries", 'let pair = (format!("Trash {untracked_count} files?"), "Trash"); let prefix = "Trash ";', {"Trash {untracked_count} files?", "Trash", "Trash "}),
            ("crates/git_ui/src/git_panel.rs", "build_context_menu", 'let label = if count == 1 { "File" } else { "Files" };', {"File", "Files"}),
            ("crates/tabular_data_preview/src/parser.rs", "from_json_lines", 'let error = format!("Cannot preview JSONL line {}: expected a JSON object", line + 1);', {"Cannot preview JSONL line {}: expected a JSON object"}),
        ]
        for path, function, body, expected in cases:
            with self.subTest(path=path, function=function):
                source = f"fn {function}() {{ {body} }}"
                occurrences = extract_ui_strings_from_source(source, relative_path=path)
                self.assertEqual({o.source for o in occurrences}, expected)
                self.assertEqual(len(occurrences), len(expected))
                for occurrence in occurrences:
                    self.assertTrue(source.encode()[occurrence.start_byte:occurrence.end_byte].startswith(b'"'))

    def test_function_scoped_ui_values_exclude_tests_logs_and_other_contexts(self) -> None:
        source = '\n'.join([
            'fn plan_summary_label() { log::debug!("All Done"); tracing::info!("Cancelled"); let counter = format!("{}/{entry_count}", completed); }',
            'fn protocol_value() { let value = "All Done"; }',
            '#[cfg(test)] mod tests { fn plan_summary_label() { assert_eq!(value, "All Done"); } }',
            '#[gpui::test] fn plan_summary_label() { let value = "Cancelled"; }',
        ])
        self.assertEqual(extract_ui_strings_from_source(source, relative_path="crates/agent_ui/src/conversation_view.rs"), [])
        self.assertEqual(extract_ui_strings_from_source('fn plan_summary_label() { "All Done" }', relative_path="crates/protocol/src/lib.rs"), [])

    def test_extracts_v1_20_1_indirect_ui_strings(self) -> None:
        emmet_source = "\n".join(
            [
                "fn wrap(editor: &mut Editor) {",
                '    editor.show_inline_input("Emmet abbreviation, e.g. ul>li*", position);',
                "}",
                "fn no_expansion_message(abbreviation: &str) -> String {",
                '    format!("No Emmet expansion for {abbreviation:?}")',
                "}",
            ]
        )
        watcher_source = "\n".join(
            [
                'const EXCLUSION_SCOPE: &str = "Patterns Zed skips when scanning your open local projects. Excluded files may still produce watcher events.";',
                "impl WatcherTab {",
                "    fn label(self) -> &'static str {",
                '        match self { Self::RawEvents => "Raw Events", Self::WatchRoots => "Watch Roots", Self::ScanExclusions => "Scan Exclusions" }',
                "    }",
                "    fn description(self) -> &'static str {",
                '        match self { Self::RawEvents => "Raw watcher notifications, oldest first. Times are shown in your local time zone.", Self::WatchRoots => "Live native and polling watch roots across the app.", Self::ScanExclusions => EXCLUSION_SCOPE }',
                "    }",
                "    fn empty_message(self) -> &'static str {",
                '        match self { Self::RawEvents => "Waiting for filesystem watcher events…", Self::WatchRoots => "No watch roots.", Self::ScanExclusions => "No local projects are open." }',
                "    }",
                "}",
                "fn render(window: &mut Window, error: Error) {",
                '    window.set_window_title("Debug Filesystem Watching");',
                '    let save_error = format!("Save failed: {error:#}");',
                "}",
            ]
        )
        skill_source = "\n".join(
            [
                "impl SkillLoadWarning {",
                "    fn message(&self) -> String {",
                '        format!("Skill description is {actual_len} characters, exceeding the {max_len}-character limit. The skill was loaded, but long descriptions may consume more model-context tokens.")',
                "    }",
                "}",
                "fn validate_description() {",
                '    Err(formatcp!("Skill description must be at most {MAX_SKILL_DESCRIPTION_LEN} characters"));',
                "}",
            ]
        )

        sources = {
            occurrence.source
            for source, path in (
                (emmet_source, "crates/editor/src/emmet_ext.rs"),
                (watcher_source, "crates/zed/src/watcher_debug.rs"),
                (skill_source, "crates/agent_skills/agent_skills.rs"),
            )
            for occurrence in extract_ui_strings_from_source(source, path)
        }

        self.assertTrue(
            {
                "Emmet abbreviation, e.g. ul>li*",
                "No Emmet expansion for {abbreviation:?}",
                "Debug Filesystem Watching",
                "Raw Events",
                "Watch Roots",
                "Scan Exclusions",
                "Raw watcher notifications, oldest first. Times are shown in your local time zone.",
                "Live native and polling watch roots across the app.",
                "Patterns Zed skips when scanning your open local projects. Excluded files may still produce watcher events.",
                "Waiting for filesystem watcher events…",
                "No watch roots.",
                "No local projects are open.",
                "Save failed: {error:#}",
                "Skill description is {actual_len} characters, exceeding the {max_len}-character limit. The skill was loaded, but long descriptions may consume more model-context tokens.",
                "Skill description must be at most {MAX_SKILL_DESCRIPTION_LEN} characters",
            }.issubset(sources)
        )

    def test_extracts_platform_modifier_concat_messages_from_known_ui_sinks(self) -> None:
        source = "\n".join(
            [
                "fn render() {",
                '    Tooltip::with_meta("View conflicts", None, concat!("Use ", ui::alt_key_name!(), "+click to show all conflicts"), cx);',
                '    Label::new(concat!("Display predictions inline only when holding a modifier key (", ui::alt_key_name!(), " by default)."));',
                '    log::info!(concat!("internal ", ui::alt_key_name!(), " message"));',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/keymap_editor/src/keymap_editor.rs",
        )
        by_source = {occurrence.source: occurrence for occurrence in occurrences}

        self.assertIn("Use {modifier}+click to show all conflicts", by_source)
        self.assertIn(
            "Display predictions inline only when holding a modifier key ({modifier} by default).",
            by_source,
        )
        self.assertNotIn("internal {modifier} message", by_source)
        self.assertEqual(
            by_source["Use {modifier}+click to show all conflicts"].kind,
            "platform_modifier_format",
        )

    def test_extracts_high_confidence_ui_string_literals(self) -> None:
        source = "\n".join(
            [
                "fn app_menus() {",
                '    MenuItem::action("Open Settings", zed_actions::OpenSettings);',
                '    Label::new("Welcome to Zed");',
                '    Button::new("save", "Save All");',
                '    Tooltip::text("Leave Call");',
                '    editor.set_placeholder_text("Search channels…", window, cx);',
                '    let id = "not visible";',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/example/src/lib.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Open Settings", "Welcome to Zed", "Save All", "Leave Call", "Search channels…"})
        self.assertEqual(by_source["Open Settings"].call, "MenuItem::action")
        self.assertEqual(by_source["Open Settings"].kind, "menu_item")
        self.assertEqual(by_source["Save All"].call, "Button::new")
        self.assertEqual(by_source["Save All"].line, 4)

    def test_skips_excluded_paths(self) -> None:
        occurrences = extract_ui_strings_from_source(
            'Label::new("Fixture Text");',
            relative_path="crates/agent/src/tools/evals/fixtures/example.rs",
        )

        self.assertEqual(occurrences, [])

        occurrences = extract_ui_strings_from_source(
            'Label::new("Test Text");',
            relative_path="crates/project_panel/src/project_panel_tests.rs",
        )

        self.assertEqual(occurrences, [])

    def test_skips_commented_out_ui_calls_in_non_doc_sources(self) -> None:
        occurrences = extract_ui_strings_from_source(
            '// div().child("notebook controls")',
            relative_path="crates/repl/src/notebook/notebook_ui.rs",
        )

        self.assertEqual(occurrences, [])

    def test_extracts_call_literals_inside_macro_token_trees(self) -> None:
        source = "\n".join(
            [
                "fn app_menus() {",
                "    vec![",
                '        MenuItem::action("Open Settings", zed_actions::OpenSettings),',
                '        MenuItem::action("Save All", workspace::SaveAll),',
                "    ];",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/zed/src/zed/app_menus.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Open Settings", "Save All"},
        )

    def test_extracts_action_doc_comments_inside_actions_macro(self) -> None:
        source = "\n".join(
            [
                "actions!(",
                "    agent,",
                "    [",
                "        /// Cycles through favorited models in the ACP model selector.",
                "        CycleFavoriteModels,",
                "        /// Opens the permission granularity dropdown for the current tool call.",
                "        #[action(name = \"OpenPermissionDropdown\")]",
                "        OpenPermissionDropdownAction,",
                "    ]",
                ");",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/agent_ui.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Cycles through favorited models in the ACP model selector.",
                "Opens the permission granularity dropdown for the current tool call.",
            },
        )
        self.assertEqual(
            by_source["Cycles through favorited models in the ACP model selector."].kind,
            "action_description",
        )
        self.assertEqual(
            by_source["Opens the permission granularity dropdown for the current tool call."].call,
            "action_doc_comment",
        )

    def test_extracts_doc_comments_for_derive_action_structs(self) -> None:
        source = "\n".join(
            [
                "/// Action to authorize a tool call with a specific permission option.",
                "/// This is used by the permission granularity dropdown to authorize tool calls.",
                "#[derive(Clone, PartialEq, Deserialize, JsonSchema, Action)]",
                "#[action(namespace = agent)]",
                "pub struct AuthorizeToolCall {",
                "    pub tool_call_id: String,",
                "}",
                "",
                "/// A normal model doc comment.",
                "#[derive(Clone, PartialEq)]",
                "pub struct NotAnAction;",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/agent_ui.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Action to authorize a tool call with a specific permission option.",
                "This is used by the permission granularity dropdown to authorize tool calls.",
            },
        )

    def test_extracts_action_doc_literals_from_split_structs_macro(self) -> None:
        source = "\n".join(
            [
                "macro_rules! split_structs {",
                "    ($($name:ident => $doc:literal),* $(,)?) => {",
                "        $(",
                "            #[doc = $doc]",
                "            #[derive(Clone, PartialEq, Debug, Deserialize, JsonSchema, Default, Action)]",
                "            pub struct $name;",
                "        )*",
                "    };",
                "}",
                "split_structs!(",
                '    SplitLeft => "Splits the pane to the left.",',
                '    SplitRight => "Splits the pane to the right.",',
                '    SplitVertical => "Splits the pane vertically."',
                ");",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/workspace/src/pane.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Splits the pane to the left.",
                "Splits the pane to the right.",
                "Splits the pane vertically.",
            },
        )
        self.assertEqual(by_source["Splits the pane to the right."].kind, "action_description")
        self.assertEqual(by_source["Splits the pane to the right."].call, "split_structs")

    def test_extracts_multiline_menu_item_actions_inside_macro_token_trees(self) -> None:
        source = "\n".join(
            [
                "fn app_menus() {",
                "    vec![",
                "        MenuItem::action(",
                '            "Open Recent...",',
                "            zed_actions::OpenRecent { create_new_window: false },",
                "        ),",
                "    ];",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/zed/src/zed/app_menus.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Open Recent..."},
        )

    def test_extracts_os_menu_item_actions(self) -> None:
        source = "\n".join(
            [
                "fn app_menus() {",
                '    MenuItem::os_action("Undo", editor::actions::Undo, OsAction::Undo);',
                '    MenuItem::os_action("Redo", editor::actions::Redo, OsAction::Redo);',
                "    MenuItem::os_action(",
                '        "Select All",',
                "        editor::actions::SelectAll,",
                "        OsAction::SelectAll,",
                "    );",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/zed/src/zed/app_menus.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Undo", "Redo", "Select All"})
        self.assertEqual(by_source["Undo"].call, "MenuItem::os_action")
        self.assertEqual(by_source["Undo"].kind, "menu_item")

    def test_extracts_app_menu_names_from_app_menus_only(self) -> None:
        source = "\n".join(
            [
                "fn app_menus() -> Vec<Menu> {",
                "    vec![Menu {",
                '        name: "Editor Layout".into(),',
                "        disabled: false,",
                "        items: vec![],",
                "    }]",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/zed/src/zed/app_menus.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Editor Layout"})
        self.assertEqual(by_source["Editor Layout"].call, "Menu.name")
        self.assertEqual(by_source["Editor Layout"].kind, "menu")

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/model_selector.rs",
        )

        self.assertEqual(occurrences, [])

    def test_extracts_visible_labels_when_identifier_argument_is_not_literal(self) -> None:
        source = "\n".join(
            [
                "fn render(id: SharedString) {",
                '    Button::new(id.clone(), "Trust and Continue");',
                '    Headline::new("Unrecognized Workspace");',
                '    Checkbox::new("trust-parent", ToggleState::Unselected)',
                '        .label("Trust all projects in parent directory");',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/workspace/src/trust.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Trust and Continue",
                "Unrecognized Workspace",
                "Trust all projects in parent directory",
            },
        )
        self.assertEqual(by_source["Trust and Continue"].call, "Button::new")
        self.assertEqual(by_source["Unrecognized Workspace"].kind, "headline")
        self.assertEqual(by_source["Trust all projects in parent directory"].call, "label")

    def test_extracts_quick_action_bar_button_tooltips(self) -> None:
        source = "\n".join(
            [
                "fn render(focus_handle: FocusHandle) {",
                "    QuickActionBarButton::new(",
                '        "toggle buffer search",',
                "        search::SEARCH_ICON,",
                "        false,",
                "        Box::new(buffer_search::Deploy::find()),",
                "        focus_handle.clone(),",
                '        "Buffer Search",',
                "        move |_, window, cx| {},",
                "    );",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/zed/src/zed/quick_action_bar.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Buffer Search"})
        self.assertEqual(by_source["Buffer Search"].call, "QuickActionBarButton::new")
        self.assertEqual(by_source["Buffer Search"].kind, "tooltip")

    def test_extracts_buttons_with_tuple_ids_inside_macro_token_trees(self) -> None:
        source = "\n".join(
            [
                "fn render(row: u32, focus_handle: FocusHandle) {",
                "    h_flex().children(vec![",
                '        Button::new(("reject", row as u64), "Reject"),',
                '        Button::new(("keep", row as u64), "Keep"),',
                "        IconButton::new(\"hunk-up\", IconName::ArrowUp)",
                "            .tooltip(Tooltip::for_action_title_in(",
                '                "Previous Hunk",',
                "                &GoToPreviousHunk,",
                "                &focus_handle,",
                "            )),",
                "    ]);",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/agent_diff.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Reject", "Keep", "Previous Hunk"})
        self.assertEqual(by_source["Reject"].call, "Button::new")
        self.assertEqual(by_source["Reject"].kind, "button")
        self.assertEqual(by_source["Previous Hunk"].call, "Tooltip::for_action_title")
        self.assertEqual(by_source["Previous Hunk"].kind, "tooltip")

    def test_extracts_edit_prediction_popover_labels(self) -> None:
        source = "\n".join(
            [
                "fn render() {",
                "    self.render_edit_prediction_end_of_line_popover(",
                '        "Accept",',
                "        editor_snapshot,",
                "        visible_row_range,",
                "        target_display_point,",
                "        line_height,",
                "        scroll_pixel_position,",
                "        content_origin,",
                "        editor_width,",
                "        window,",
                "        cx,",
                "    );",
                "    self.render_edit_prediction_line_popover(",
                '        "Jump to Edit",',
                "        Some(IconName::ArrowUp),",
                "        window,",
                "        cx,",
                "    );",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/editor/src/edit_prediction.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Accept", "Jump to Edit"})
        self.assertEqual(by_source["Accept"].call, "render_edit_prediction_end_of_line_popover")
        self.assertEqual(by_source["Accept"].kind, "edit_prediction_popover")
        self.assertEqual(by_source["Jump to Edit"].call, "render_edit_prediction_line_popover")
        self.assertEqual(by_source["Jump to Edit"].kind, "edit_prediction_popover")

    def test_extracts_welcome_section_titles_from_static_content(self) -> None:
        source = "\n".join(
            [
                "struct SectionEntry {",
                "    title: &'static str,",
                "}",
                "const CONTENT: (Section<1>, Section<1>) = (",
                "    Section {",
                '        title: "Get Started",',
                "        entries: [",
                "            SectionEntry {",
                '                title: "Open Command Palette",',
                "            },",
                "        ],",
                "    },",
                "    Section {",
                '        title: "Configure",',
                "        entries: [",
                "            SectionEntry {",
                '                title: "Customize Keymaps",',
                "            },",
                "        ],",
                "    },",
                ");",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/workspace/src/welcome.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {"Get Started", "Open Command Palette", "Configure", "Customize Keymaps"},
        )
        self.assertEqual(by_source["Open Command Palette"].call, "WelcomeSection.title")
        self.assertEqual(by_source["Open Command Palette"].kind, "welcome_section_title")

    def test_extracts_agent_configuration_section_titles_and_descriptions(self) -> None:
        source = "\n".join(
            [
                "fn render() {",
                "    self.render_section_title(",
                '        "LLM Providers",',
                '        "Add at least one provider to use AI-powered features with Zed\'s native agent.",',
                "        popover_menu.into_any_element(),",
                "    );",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/agent_configuration.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "LLM Providers",
                "Add at least one provider to use AI-powered features with Zed's native agent.",
            },
        )
        self.assertEqual(by_source["LLM Providers"].call, "render_section_title")
        self.assertEqual(by_source["LLM Providers"].kind, "section_title")
        self.assertEqual(
            by_source["Add at least one provider to use AI-powered features with Zed's native agent."].kind,
            "section_description",
        )

    def test_extracts_settings_page_struct_field_text(self) -> None:
        source = "\n".join(
            [
                "fn page() -> SettingsPage {",
                "    SettingsPage {",
                '        title: "Developer",',
                "        items: Box::new([",
                '            SettingsPageItem::SectionHeader("Feature Flags"),',
                "            SettingsPageItem::SettingItem(SettingItem {",
                '                title: "Project Name",',
                '                description: "The displayed name of this project.",',
                "                metadata: Some(Box::new(SettingsFieldMetadata {",
                '                    placeholder: Some("Project Name"),',
                "                })),",
                "            }),",
                "        ]),",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_ui/src/page_data.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Developer",
                "Feature Flags",
                "Project Name",
                "The displayed name of this project.",
            },
        )
        self.assertEqual(by_source["Developer"].kind, "settings_page_title")
        self.assertEqual(by_source["Feature Flags"].call, "SettingsPageItem::SectionHeader")
        self.assertEqual(by_source["The displayed name of this project."].kind, "setting_description")

    def test_extracts_language_model_effort_labels(self) -> None:
        source = "\n".join(
            [
                "fn supported_effort_levels(effort: ReasoningEffort) {",
                "    vec![",
                "        language_model::LanguageModelEffortLevel {",
                '            name: "Low".into(),',
                '            value: "low".into(),',
                "            is_default: false,",
                "        },",
                "    ];",
                "    match effort {",
                '        ReasoningEffort::None => ("None", "none"),',
                '        ReasoningEffort::XHigh => ("Extra High", "xhigh"),',
                "    };",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/language_models/src/provider/open_ai.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Low", "Extra High"})
        self.assertEqual(by_source["Low"].call, "LanguageModelEffortLevel.name")
        self.assertEqual(by_source["Extra High"].call, "reasoning_effort_display")
        self.assertEqual(by_source["Extra High"].kind, "language_model_effort_label")

    def test_extracts_visible_strings_inside_ui_expression_arguments(self) -> None:
        source = "\n".join(
            [
                "fn render(copied: bool, notification_id: NotificationId, search_query: &str, cx: &mut App) {",
                '    Label::new(if copied { "Copied!" } else { "Copy" });',
                '    Label::new(format!("No settings match \\"{}\\"", search_query));',
                "    Button::new(",
                '        "cancel",',
                '        if copied { "Cancel" } else { "Dismiss" },',
                "    );",
                "    Tooltip::text(if copied {",
                '        "Show All Threads"',
                "    } else {",
                '        "Show Only Archived Threads"',
                "    });",
                '    Toast::new(notification_id.clone(), "No more matches");',
                '    StatusToast::new("No threads found to import.", cx, |this, _cx| this);',
                '    ErrorMessagePrompt::new("Couldn\'t load release notes", cx);',
                '    MessageNotification::new(format!("Updated to {app_name} {}", version), cx);',
                '    ModalHeader::new().headline("Import External Agent Threads");',
                '    SectionHeader::new("Recent Projects");',
                '    CopyButton::new("copy-error-message", message).tooltip_label("Copy Error Message");',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/workspace/src/notifications.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Copied!",
                "Copy",
                'No settings match "{}"',
                "Cancel",
                "Dismiss",
                "Show All Threads",
                "Show Only Archived Threads",
                "No more matches",
                "No threads found to import.",
                "Couldn't load release notes",
                "Updated to {app_name} {}",
                "Import External Agent Threads",
                "Recent Projects",
                "Copy Error Message",
            },
        )
        self.assertEqual(by_source["No more matches"].kind, "toast")
        self.assertEqual(by_source["Import External Agent Threads"].call, "headline")
        self.assertEqual(by_source["Copy Error Message"].call, "tooltip_label")

    def test_extracts_prompt_callout_and_tooltip_meta_strings(self) -> None:
        source = "\n".join(
            [
                "fn render(window: &mut Window, cx: &mut App) {",
                '    window.prompt(PromptLevel::Warning, "Discard changes?", Some("This cannot be undone."), &["Discard", "Cancel"], cx);',
                "    Callout::new()",
                '        .title("Authentication Required")',
                '        .description("Sign in again to continue.");',
                '    ModalHeader::new().description("Choose which agents to include.");',
                '    Tooltip::with_meta("Locked File", None, "This file is read-only", cx);',
                '    Tooltip::for_action_title("Switch Branch", &SwitchBranch);',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/workspace/src/pane.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Discard changes?",
                "This cannot be undone.",
                "Discard",
                "Cancel",
                "Authentication Required",
                "Sign in again to continue.",
                "Choose which agents to include.",
                "Locked File",
                "This file is read-only",
                "Switch Branch",
            },
        )
        self.assertEqual(by_source["Discard changes?"].kind, "prompt_message")
        self.assertEqual(by_source["Discard"].kind, "prompt_answer")
        self.assertEqual(by_source["Authentication Required"].call, "title")
        self.assertEqual(by_source["This file is read-only"].kind, "tooltip_meta")

    def test_extracts_direct_shared_string_literals_as_review_candidates(self) -> None:
        source = "\n".join(
            [
                "fn render() {",
                '    let model = SharedString::from("Select a Model");',
                '    let call = SharedString::new("Current Call");',
                '    let label = SharedString::new_static("Offline");',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/agent_model_selector.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Select a Model", "Current Call", "Offline"})
        self.assertEqual(by_source["Select a Model"].kind, "shared_string")

    def test_skips_shared_strings_inside_adapter_language_name(self) -> None:
        source = "\n".join(
            [
                "impl DebugAdapter for GoDebugAdapter {",
                "    fn adapter_language_name(&self) -> Option<LanguageName> {",
                '        Some(SharedString::new_static("Go").into())',
                "    }",
                "",
                "    fn transient_label(&self) -> SharedString {",
                '        SharedString::new_static("Delve")',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/dap_adapters/src/go.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertNotIn("Go", by_source)
        self.assertIn("Delve", by_source)

    def test_extracts_agent_permission_option_labels(self) -> None:
        source = "\n".join(
            [
                "fn build_permission_options(tool_name: &str, display_name: &str) {",
                "    vec![",
                "        acp::PermissionOption::new(",
                '            acp::PermissionOptionId::new("allow"),',
                '            "Only this time",',
                "            acp::PermissionOptionKind::AllowOnce,",
                "        ),",
                "        acp::PermissionOption::new(",
                '            acp::PermissionOptionId::new(format!("always_allow:{tool_name}")),',
                '            format!("Always for {}", tool_name.replace(\'_\', " ")),',
                "            acp::PermissionOptionKind::AllowAlways,",
                "        ),",
                "        acp::PermissionOption::new(",
                '            acp::PermissionOptionId::new(format!("always_allow_mcp:{tool_name}")),',
                '            format!("Always for {display_name} MCP tool"),',
                "            acp::PermissionOptionKind::AllowAlways,",
                "        ),",
                "    ];",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent/src/thread.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Only this time",
                "Always for {}",
                "Always for {display_name} MCP tool",
            },
        )
        self.assertEqual(by_source["Only this time"].kind, "permission_option")
        self.assertEqual(by_source["Always for {}"].call, "PermissionOption::new")

    def test_extracts_agent_sandbox_permission_strings(self) -> None:
        source = "\n".join(
            [
                "fn authorize_sandbox() {",
                "    acp::PermissionOption::new(",
                '        acp::PermissionOptionId::new("allow"),',
                '        "Allow once",',
                "        acp::PermissionOptionKind::AllowOnce,",
                "    );",
                "    acp::PermissionOption::new(",
                '        acp::PermissionOptionId::new("allow_thread"),',
                '        "Allow for this thread",',
                "        acp::PermissionOptionKind::AllowAlways,",
                "    );",
                "    acp::PermissionOption::new(",
                '        acp::PermissionOptionId::new("allow_always"),',
                '        "Allow always",',
                "        acp::PermissionOptionKind::AllowAlways,",
                "    );",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent/src/thread.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {"Allow once", "Allow for this thread", "Allow always"},
        )
        self.assertEqual(by_source["Allow always"].kind, "permission_option")

    def test_extracts_terminal_sandbox_approval_title_fragments(self) -> None:
        source = "\n".join(
            [
                "fn sandbox_approval_title(request: &SandboxRequest) -> String {",
                "    if request.unsandboxed {",
                '        return "Allow this command to run outside the sandbox?".to_string();',
                "    }",
                "    let mut parts = Vec::new();",
                "    if request.network {",
                '        parts.push("network access".to_string());',
                "    }",
                "    if request.allow_fs_write_all {",
                '        parts.push("unrestricted filesystem writes".to_string());',
                "    } else if !request.write_paths.is_empty() {",
                '        parts.push(format!("write access to {}", write_path_summary(&request.write_paths)));',
                "    }",
                "    match parts.as_slice() {",
                '        [] => "Allow this command extra permissions?".to_string(),',
                '        [only] => format!("Allow {only}?"),',
                '        [first, second] => format!("Allow {first} and {second}?"),',
                '        _ => format!("Allow {}?", parts.join(", ")),',
                "    }",
                "}",
                "fn write_path_summary(paths: &[PathBuf]) -> String {",
                "    match paths {",
                '        [] => "0 paths".to_string(),',
                '        paths => format!("{} paths", paths.len()),',
                "    }",
                "}",
                "fn network_clause(network: &NetworkRequest) -> Option<String> {",
                "    match network {",
                "        NetworkRequest::None => None,",
                '        NetworkRequest::AnyHost => Some("arbitrary network access".to_string()),',
                "        NetworkRequest::Hosts(hosts) => Some(format_hosts_clause(hosts)),",
                "    }",
                "}",
                "fn format_hosts_clause(hosts: &[HostPattern]) -> String {",
                "    match hosts {",
                '        [] => "network access".to_string(),',
                '        [single] => format!("network access to {single}"),',
                '        [first, second] => format!("network access to {first} and {second}"),',
                '        _ => format!("network access to {}, and {last}", init.join(", ")),',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent/src/tools/terminal_tool.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Allow this command to run outside the sandbox?",
                "network access",
                "unrestricted filesystem writes",
                "write access to {}",
                "Allow this command extra permissions?",
                "Allow {only}?",
                "Allow {first} and {second}?",
                "Allow {}?",
                "0 paths",
                "{} paths",
                "arbitrary network access",
                "network access to {single}",
                "network access to {first} and {second}",
                "network access to {}, and {last}",
            },
        )

    def test_extracts_linux_wsl_sandbox_user_facing_messages(self) -> None:
        source = "\n".join(
            [
                "impl LinuxWslSandboxError {",
                "    pub fn user_facing_message(&self) -> String {",
                "        match self {",
                "            LinuxWslSandboxError::BwrapNotFound => {",
                '                "No usable `bwrap` binary was found on your PATH. Install Bubblewrap to let the agent sandbox terminal commands.".to_string()',
                "            }",
                "            LinuxWslSandboxError::SetuidRejected => {",
                '                "The only `bwrap` available is setuid-root, which Zed refuses to run. Install a non-setuid Bubblewrap to let the agent sandbox terminal commands.".to_string()',
                "            }",
                "            LinuxWslSandboxError::SandboxProbeFailed => {",
                '                "`bwrap` is installed but couldn\'t create a sandbox, likely because unprivileged user namespaces are disabled on this system.".to_string()',
                "            }",
                "        }",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/acp_thread/src/terminal.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "No usable `bwrap` binary was found on your PATH. Install Bubblewrap to let the agent sandbox terminal commands.",
                "The only `bwrap` available is setuid-root, which Zed refuses to run. Install a non-setuid Bubblewrap to let the agent sandbox terminal commands.",
                "`bwrap` is installed but couldn't create a sandbox, likely because unprivileged user namespaces are disabled on this system.",
            },
        )
        self.assertEqual(
            by_source[
                "No usable `bwrap` binary was found on your PATH. Install Bubblewrap to let the agent sandbox terminal commands."
            ].kind,
            "sandbox_error_message",
        )

    def test_extracts_empty_agent_draft_placeholder_label(self) -> None:
        source = "\n".join(
            [
                "pub fn empty_draft_placeholder_label(agent_name: &str) -> SharedString {",
                '    format!("New {} Thread", agent_name).into()',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/draft_prompt_store.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"New {} Thread"})
        self.assertEqual(by_source["New {} Thread"].kind, "agent_thread_title")

    def test_extracts_agent_config_action_tooltip_labels(self) -> None:
        source = "\n".join(
            [
                "fn render() {",
                "    content = content",
                "        .child(action_tooltip_container(",
                '            "Cycle Favorite Models",',
                "            KeyBinding::for_action(&CycleFavoriteModels, cx),",
                "        ));",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/config_options.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Cycle Favorite Models"})
        self.assertEqual(by_source["Cycle Favorite Models"].kind, "tooltip")

    def test_extracts_rules_to_skills_migration_toast(self) -> None:
        source = "\n".join(
            [
                "fn rerun_rules_to_skills_migration() {",
                "    show_rules_to_skills_migration_toast(",
                "        &workspace,",
                '        "Rules-to-skills migration rerun. Please double-check AGENTS.md and Skills for missing or duplicated prompts.",',
                "        cx,",
                "    );",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/agent_ui.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Rules-to-skills migration rerun. Please double-check AGENTS.md and Skills for missing or duplicated prompts.",
            },
        )
        self.assertEqual(
            by_source[
                "Rules-to-skills migration rerun. Please double-check AGENTS.md and Skills for missing or duplicated prompts."
            ].kind,
            "toast",
        )

    def test_extracts_agent_loading_fallbacks(self) -> None:
        source = "\n".join(
            [
                "fn render() {",
                '    let label_text = self.loading_status.clone().unwrap_or_else(|| "Loading…".into());',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/conversation_view.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Loading…"})
        self.assertEqual(by_source["Loading…"].kind, "loading_label")

    def test_extracts_skill_load_error_messages(self) -> None:
        source = "\n".join(
            [
                "fn load(error: anyhow::Error) {",
                "    SkillLoadError {",
                "        path: path.clone(),",
                '        message: format!("Failed to scan project skills: {}", error),',
                "    };",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent/src/agent.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Failed to scan project skills: {}"})
        self.assertEqual(by_source["Failed to scan project skills: {}"].kind, "skill_load_error")

    def test_extracts_git_and_editor_header_refactor_patterns(self) -> None:
        source = "\n".join(
            [
                "fn render(context_menu: ContextMenu, count: usize, text: SharedString) {",
                '    context_menu.header(format!("Commit {sha_short}"));',
                '    ui::DiffStat::new("changes", 1, 2).tooltip("Total tracked changes");',
                '    let filename = filename.unwrap_or_else(|| "untitled".into());',
                '    let subject: SharedString = "Loading…".into();',
                "    Tooltip::with_meta_in(",
                '        "Fold Excerpt",',
                "        Some(&ToggleFold),",
                '        format!("{} to toggle all", text_for_keystroke(&Modifiers::alt(), "click", cx)),',
                "        &focus_handle,",
                "        cx,",
                "    );",
                "}",
                "fn format_timestamp(timestamp: i64) -> String {",
                '    return "Unknown".to_string();',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui/src/git_graph.rs",
        ) + extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui/src/git_panel.rs",
        ) + extract_ui_strings_from_source(
            source,
            relative_path="crates/editor/src/element/header.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertTrue(
            {
                "Commit {sha_short}",
                "Total tracked changes",
                "untitled",
                "Loading…",
                "Unknown",
                "click",
            }.issubset(by_source)
        )
        self.assertEqual(by_source["Commit {sha_short}"].kind, "context_menu_header")
        self.assertEqual(by_source["Total tracked changes"].kind, "tooltip")

    def test_extracts_multibuffer_default_title_without_test_assertions(self) -> None:
        source = "\n".join(
            [
                "impl MultiBuffer {",
                '    pub const DEFAULT_TITLE: &str = "untitled";',
                "}",
                "#[cfg(test)]",
                "mod tests {",
                '    assert_eq!(multibuffer.title(cx), "untitled");',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/multi_buffer/src/multi_buffer.rs",
        )

        self.assertEqual(len(occurrences), 1)
        self.assertEqual(occurrences[0].source, "untitled")
        self.assertEqual(occurrences[0].call, "MultiBuffer::DEFAULT_TITLE")
        self.assertEqual(occurrences[0].kind, "default_title")
        self.assertEqual(occurrences[0].line, 2)

    def test_extracts_deferred_terminal_permission_denial_outputs(self) -> None:
        source = "\n".join(
            [
                "async fn run(want_unsandboxed: bool) -> Result<String> {",
                "    if let Err(error) = approve.await {",
                "        if want_unsandboxed {",
                "            return Ok(format!(",
                '                "Command cancelled: user denied permission to run outside the sandbox ({error})."',
                "            ));",
                "        }",
                "        return Ok(format!(",
                '            "Command cancelled: user denied the requested sandbox permissions ({error})."',
                "        ));",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent/src/tools/terminal_tool.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Command cancelled: user denied permission to run outside the sandbox ({error}).",
                "Command cancelled: user denied the requested sandbox permissions ({error}).",
            },
        )
        self.assertEqual(
            by_source[
                "Command cancelled: user denied permission to run outside the sandbox ({error})."
            ].kind,
            "agent_tool_output",
        )

    def test_extracts_binary_file_errors_from_all_production_sources(self) -> None:
        cases = [
            "crates/project/src/git_store.rs",
            "crates/worktree/src/worktree.rs",
            "crates/language/src/buffer.rs",
        ]
        source = (
            'anyhow::ensure!(!is_binary, "Binary files are not supported");\n'
            'assert_eq!(error.to_string(), "Binary files are not supported");\n'
        )
        for relative_path in cases:
            with self.subTest(relative_path=relative_path):
                occurrences = extract_ui_strings_from_source(source, relative_path)
                self.assertEqual(
                    [occurrence.source for occurrence in occurrences],
                    ["Binary files are not supported"],
                )
                self.assertEqual(occurrences[0].kind, "error_detail")

    def test_extracts_deferred_skill_share_link_errors(self) -> None:
        source = "\n".join(
            [
                "pub fn decode_skill_share_link(link: &str) -> Result<String> {",
                '    let url = Url::parse(link).context("skill share link is not a valid URL")?;',
                "    anyhow::ensure!(",
                "        url.scheme() == SKILL_SHARE_LINK_SCHEME,",
                '        "not a skill share link"',
                "    );",
                "    let data = url",
                "        .query_pairs()",
                "        .find_map(|(key, value)| (key == SKILL_SHARE_LINK_DATA_PARAM).then_some(value))",
                '        .context("skill share link is missing the `data` parameter")?;',
                "    let bytes = base64::engine::general_purpose::URL_SAFE_NO_PAD",
                "        .decode(data.as_bytes())",
                '        .context("skill share link `data` is not valid base64")?;',
                "    anyhow::ensure!(",
                "        bytes.len() <= MAX_SKILL_FILE_SIZE,",
                '        "shared skill exceeds the maximum size of {MAX_SKILL_FILE_SIZE} bytes"',
                "    );",
                '    String::from_utf8(bytes).context("skill share link `data` is not valid UTF-8")?;',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_skills/agent_skills.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "skill share link is not a valid URL",
                "not a skill share link",
                "skill share link is missing the `data` parameter",
                "skill share link `data` is not valid base64",
                "shared skill exceeds the maximum size of {MAX_SKILL_FILE_SIZE} bytes",
                "skill share link `data` is not valid UTF-8",
            },
        )
        self.assertEqual(
            by_source["skill share link is not a valid URL"].kind,
            "skill_share_link_error",
        )

    def test_extracts_deferred_git_notify_errors(self) -> None:
        source = "\n".join(
            [
                "fn deploy(stage: bool) -> Result<()> {",
                '    let result: Result<()> = Err(anyhow!("No active repository"));',
                '    let base_ref = default_branch.await??.context("Could not determine default branch")?;',
                "    repository.stage_entries(vec![repo_path], cx).await.with_context(|| {",
                "        if stage {",
                '            "failed to stage file"',
                "        } else {",
                '            "failed to unstage file"',
                "        }",
                "    })?;",
                "    Ok(())",
                "}",
            ]
        )

        occurrences = (
            extract_ui_strings_from_source(
                source,
                relative_path="crates/git_ui/src/project_diff.rs",
            )
            + extract_ui_strings_from_source(
                source,
                relative_path="crates/git_ui/src/solo_diff_view.rs",
            )
            + extract_ui_strings_from_source(
                'base_ref.ok_or_else(|| anyhow!("Could not determine default branch"))?;',
                relative_path="crates/agent_ui/src/message_editor.rs",
            )
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "No active repository",
                "Could not determine default branch",
                "failed to stage file",
                "failed to unstage file",
            },
        )
        self.assertEqual(by_source["No active repository"].kind, "notification_error")

    def test_extracts_deferred_agent_thread_tool_errors_and_warnings(self) -> None:
        panel_source = "\n".join(
            [
                "fn create_sibling_thread(request: Request) -> Result<Info> {",
                "    return Err(anyhow!(",
                '        "Unknown agent id {id:?}. Call `list_agents_and_models` \\',
                '         to see the agents available for `create_thread`."',
                "    ));",
                '    let workspace = workspace.upgrade().ok_or_else(|| anyhow!("Source workspace is no longer available"))?;',
                '    let created = creation.await.context("failed to create worktree workspace")?;',
                "    worktree_warning = Some(",
                '        "The project contained multiple worktrees backed by the same git \\',
                '         repository, so they were consolidated into a single new worktree. \\',
                '         The new thread\'s worktree is based on one of them and may not \\',
                '         reflect the exact state of the others."',
                "            .to_string(),",
                "    );",
                '    created.workspace.read_with(cx, |workspace, cx| workspace.panel::<AgentPanel>(cx)).ok_or_else(|| anyhow!("new workspace did not register an agent panel"))?;',
                '    self.panel.upgrade().ok_or_else(|| anyhow!("Agent panel is no longer available"))?;',
                "}",
            ]
        )
        thread_source = "\n".join(
            [
                "impl AgentEnvironment for Env {",
                "    fn resume_subagent(&self) -> Result<()> {",
                '        Err(anyhow::anyhow!("Resuming subagent sessions is not supported"))',
                "    }",
                "    fn create_sibling_thread(&self) -> Task<Result<SiblingThreadInfo>> {",
                '        Task::ready(Err(anyhow::anyhow!("Creating sibling threads is not supported in this environment")))',
                "    }",
                "    fn list_available_agents(&self) -> Result<AvailableAgents> {",
                '        Err(anyhow::anyhow!("Listing available agents is not supported in this environment"))',
                "    }",
                "    fn authorize_sandbox(&self) -> Result<()> {",
                '        Err(anyhow!("Permission to run tool denied by user"))',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            panel_source,
            relative_path="crates/agent_ui/src/agent_panel.rs",
        ) + extract_ui_strings_from_source(
            thread_source,
            relative_path="crates/agent/src/thread.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Unknown agent id {id:?}. Call `list_agents_and_models` to see the agents available for `create_thread`.",
                "Source workspace is no longer available",
                "failed to create worktree workspace",
                "The project contained multiple worktrees backed by the same git repository, so they were consolidated into a single new worktree. The new thread's worktree is based on one of them and may not reflect the exact state of the others.",
                "new workspace did not register an agent panel",
                "Agent panel is no longer available",
                "Resuming subagent sessions is not supported",
                "Creating sibling threads is not supported in this environment",
                "Listing available agents is not supported in this environment",
                "Permission to run tool denied by user",
            },
        )
        self.assertEqual(
            by_source[
                "The project contained multiple worktrees backed by the same git repository, so they were consolidated into a single new worktree. The new thread's worktree is based on one of them and may not reflect the exact state of the others."
            ].kind,
            "agent_tool_warning",
        )
        self.assertEqual(
            by_source["Permission to run tool denied by user"].kind,
            "agent_tool_error",
        )

    def test_extracts_subagent_errors_with_format_tokens_and_continuations(self) -> None:
        source = r'''
fn send() {
    anyhow!("Model {model_id} is unavailable. Call list_agents_and_models to inspect available models.");
    anyhow!("The agent is nearing the end of its context window and has been \
             stopped. You can prompt the thread again to have the agent wrap up \
             or hand off its work.");
    anyhow!("User canceled");
    anyhow!("The agent reached the maximum number of tokens.");
    anyhow!("The agent reached the maximum number of allowed requests between user turns. Try prompting again.");
    anyhow!("The agent refused to process that prompt. Try again.");
    response.context("No response from subagent");
    anyhow!("No response from the agent. You can try messaging again.");
    anyhow!("{error:#}\n\nPartial subagent output (last 3 messages, up to 4096 characters each):\n\n{partial_output}");
    log::warn!("internal subagent trace");
}
'''
        expected = {
            "Model {model_id} is unavailable. Call list_agents_and_models to inspect available models.",
            "The agent is nearing the end of its context window and has been stopped. You can prompt the thread again to have the agent wrap up or hand off its work.",
            "User canceled",
            "The agent reached the maximum number of tokens.",
            "The agent reached the maximum number of allowed requests between user turns. Try prompting again.",
            "The agent refused to process that prompt. Try again.",
            "No response from subagent",
            "No response from the agent. You can try messaging again.",
            "{error:#}\n\nPartial subagent output (last 3 messages, up to 4096 characters each):\n\n{partial_output}",
        }
        occurrences = extract_ui_strings_from_source(
            source, relative_path="crates/agent/src/agent.rs",
        )
        self.assertEqual({item.source for item in occurrences}, expected)
        self.assertEqual({item.kind for item in occurrences}, {"agent_tool_error"})
        self.assertEqual(
            extract_ui_strings_from_source(source, relative_path="crates/unrelated/src/lib.rs"),
            [],
        )
        spawn_source = 'fn run() { bail!("model cannot be changed when resuming a subagent session"); }'
        spawn_errors = extract_ui_strings_from_source(
            spawn_source, relative_path="crates/agent/src/tools/spawn_agent_tool.rs",
        )
        self.assertEqual(
            [item.source for item in spawn_errors],
            ["model cannot be changed when resuming a subagent session"],
        )

    def test_extracts_compaction_error_and_opencode_catalog_errors(self) -> None:
        compaction = extract_ui_strings_from_source(
            'fn run() { error.context("Automatic context compaction failed"); }',
            relative_path="crates/agent/src/thread.rs",
        )
        self.assertEqual([item.source for item in compaction], ["Automatic context compaction failed"])
        self.assertEqual(compaction[0].kind, "thread_error_message")
        source = '''
fn parse_model_catalog() {
    anyhow!("OpenCode catalog is missing {provider_key}");
    bail!("OpenCode model metadata did not contain any compatible models");
}
'''
        errors = extract_ui_strings_from_source(source, relative_path="crates/opencode/src/catalog.rs")
        cache = '''
fn fetch() {
    futures::select_biased! { _ = timeout => bail!("model catalog request to {url} timed out"), }
}
fn fetch_resource() {
    request.with_context(|| format!("requesting model catalog at {url}"));
    bail!("model catalog request to {url} returned {}", response.status());
    log::warn!("Failed to cache OpenCode model catalog: {error:#}");
}
'''
        errors += extract_ui_strings_from_source(
            cache, relative_path="crates/language_models/src/provider/model_catalog_cache.rs",
        )
        self.assertEqual(
            {item.source for item in errors},
            {
                "OpenCode catalog is missing {provider_key}",
                "OpenCode model metadata did not contain any compatible models",
                "model catalog request to {url} timed out",
                "requesting model catalog at {url}",
                "model catalog request to {url} returned {}",
            },
        )
        self.assertEqual({item.kind for item in errors}, {"provider_model_error"})

    def test_extracts_deferred_git_graph_changed_file_count_fragments(self) -> None:
        source = "\n".join(
            [
                "fn render(changed_files_count: usize) {",
                "    Label::new(format!(",
                '        "{} Changed {}",',
                "        changed_files_count,",
                "        if changed_files_count == 1 {",
                '            "File"',
                "        } else {",
                '            "Files"',
                "        }",
                "    ));",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui/src/git_graph.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"{} Changed {}", "File", "Files"})
        self.assertEqual(by_source["{} Changed {}"].kind, "git_changed_files_count")
        self.assertEqual(by_source["File"].kind, "git_changed_files_count_fragment")

    def test_extracts_context_menu_actions_and_action_tooltips(self) -> None:
        source = "\n".join(
            [
                "fn render(menu: ContextMenu, cx: &mut App) {",
                '    menu.action("New Terminal", Box::new(NewTerminal::default()))',
                '        .action("Spawn Task", Box::new(SpawnTask));',
                '    menu.action_disabled_when(!has_git_repo, "Copy Permalink", Box::new(CopyPermalinkToLine));',
                '    Tooltip::for_action("Project Diagnostics", &Deploy, cx);',
                '    Tooltip::for_action(if zoomed { "Zoom Out" } else { "Zoom In" }, &ToggleZoom, cx);',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/workspace/src/pane.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "New Terminal",
                "Spawn Task",
                "Copy Permalink",
                "Project Diagnostics",
                "Zoom Out",
                "Zoom In",
            },
        )
        self.assertEqual(by_source["New Terminal"].kind, "context_menu_action")
        self.assertEqual(by_source["Copy Permalink"].call, "action_disabled_when")
        self.assertEqual(by_source["Project Diagnostics"].call, "Tooltip::for_action")

    def test_extracts_context_menu_entries_and_headers(self) -> None:
        source = "\n".join(
            [
                "fn render(menu: ContextMenu, request: RequestBuilder) {",
                '    menu.header("Current Thread")',
                '        .submenu("Panel Layout", |menu, _, _| menu)',
                '        .submenu_with_icon("Autofill", IconName::Wand, |menu, _, _| menu)',
                '        .item(ContextMenuEntry::new("New From Summary"))',
                '        .separator()',
                '        .header("External Agents");',
                '    request.header("Content-Type", "application/json");',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/agent_panel.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Current Thread",
                "Panel Layout",
                "Autofill",
                "New From Summary",
                "External Agents",
            },
        )
        self.assertEqual(by_source["New From Summary"].call, "ContextMenuEntry::new")
        self.assertEqual(by_source["New From Summary"].kind, "context_menu_entry")
        self.assertEqual(by_source["Current Thread"].kind, "context_menu_header")
        self.assertEqual(by_source["Panel Layout"].kind, "context_menu_submenu")

    def test_extracts_tooltip_and_link_helper_labels(self) -> None:
        source = "\n".join(
            [
                "fn render(cx: &mut App) {",
                '    Tooltip::simple("No Changes to Commit", cx);',
                '    Tooltip::new("Previous Alternative").key_binding("ctrl-up");',
                '    LoadingLabel::new("Awaiting Confirmation");',
                '    ButtonLink::new("OpenAI\'s console", "https://platform.openai.com/api-keys");',
                '    ProfileModalHeader::new("Agent Profiles", None);',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/agent_configuration.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "No Changes to Commit",
                "Previous Alternative",
                "Awaiting Confirmation",
                "OpenAI's console",
                "Agent Profiles",
            },
        )
        self.assertEqual(by_source["No Changes to Commit"].call, "Tooltip::simple")
        self.assertEqual(by_source["Previous Alternative"].call, "Tooltip::new")
        self.assertEqual(by_source["OpenAI's console"].kind, "button_link")

    def test_extracts_notification_link_and_card_button_labels(self) -> None:
        source = "\n".join(
            [
                "fn render(cx: &mut App) {",
                '    ConfiguredApiCard::new("copilot-authorized", "Authorized").button_label("Sign Out");',
                '    ErrorMessagePrompt::new(err.to_string(), cx).with_link_button("See docs", docs_url);',
                '    prompt.with_link_button("View in Browser".to_string(), url);',
                '    MessageNotification::new("Failed to load the database file.", cx)',
                '        .primary_message("File an Issue")',
                '        .secondary_message("Don\'t Show Again");',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/workspace/src/notifications.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Authorized",
                "Sign Out",
                "See docs",
                "View in Browser",
                "Failed to load the database file.",
                "File an Issue",
                "Don't Show Again",
            },
        )
        self.assertEqual(by_source["Authorized"].call, "ConfiguredApiCard::new")
        self.assertEqual(by_source["Sign Out"].call, "button_label")
        self.assertEqual(by_source["See docs"].call, "with_link_button")
        self.assertEqual(by_source["File an Issue"].kind, "notification_message")
        self.assertNotIn("copilot-authorized", by_source)

    def test_extracts_dropdown_labels_and_tab_titles(self) -> None:
        source = "\n".join(
            [
                "fn render(menu: Entity<ContextMenu>) {",
                '    DropdownMenu::new("failure-mode-dropdown", "Issue", menu);',
                '    InputField::new(window, cx, "Type an action name").label("Action");',
                "}",
                "impl Item for Onboarding {",
                "    fn tab_content_text(&self, _detail: usize, _cx: &App) -> SharedString {",
                '        "Onboarding".into()',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/onboarding/src/onboarding.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Issue", "Type an action name", "Action", "Onboarding"})
        self.assertEqual(by_source["Issue"].call, "DropdownMenu::new")
        self.assertEqual(by_source["Type an action name"].call, "InputField::new")
        self.assertEqual(by_source["Onboarding"].kind, "tab_title")

    def test_extracts_copilot_sign_in_status_messages(self) -> None:
        source = "\n".join(
            [
                'const ERROR_LABEL: &str = "Copilot Edit Predictions had issues starting. You can try reinstalling it and signing in again.";',
                "fn initiate_sign_out(window: &Window, cx: &mut App) {",
                '    copilot_toast(Some("Signing out of Copilot…"), window, cx);',
                "}",
                "fn loading_message(&self) -> Option<SharedString> {",
                '    Some("Starting Copilot…".into())',
                "}",
                "fn render_for_edit_prediction(&self) {",
                '    let start_label = "To use Copilot for edit predictions, you need to be logged in to GitHub.".into();',
                '    let no_status_label = "Copilot requires an active GitHub Copilot subscription.".into();',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/copilot_ui/src/sign_in.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Copilot Edit Predictions had issues starting. You can try reinstalling it and signing in again.",
                "Signing out of Copilot…",
                "Starting Copilot…",
                "To use Copilot for edit predictions, you need to be logged in to GitHub.",
                "Copilot requires an active GitHub Copilot subscription.",
            },
        )

    def test_extracts_direct_children_menu_links_and_documentation_asides(self) -> None:
        source = "\n".join(
            [
                "fn render(menu: ContextMenu, cx: &mut App) {",
                '    div().child("Could not open file");',
                "    menu.link(",
                '        "Go to Copilot Settings",',
                "        OpenBrowser { url }.boxed_clone(),",
                "    );",
                "    menu.link_with_handler(",
                '        "Learn More",',
                "        OpenBrowser { url }.boxed_clone(),",
                "        |_, _| {},",
                "    );",
                '    ContextMenuEntry::new("Training Data Collection")',
                "        .documentation_aside(DocumentationSide::Left, move |cx| {",
                "            let (msg, color) = match enabled {",
                '                true => ("Project identified as open source, and you\'re sharing data.", Color::Default),',
                '                false => ("Project not identified as open source. No data captured.", Color::Muted),',
                "            };",
                "            v_flex()",
                "                .child(Label::new(indoc!{",
                '                    "Help us improve our open dataset model by sharing data from open source repositories."',
                "                }))",
                "                .child(div().child(msg))",
                "        });",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/edit_prediction_ui/src/edit_prediction_button.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Could not open file",
                "Go to Copilot Settings",
                "Learn More",
                "Training Data Collection",
                "Project identified as open source, and you're sharing data.",
                "Project not identified as open source. No data captured.",
                "Help us improve our open dataset model by sharing data from open source repositories.",
            },
        )

    def test_extracts_switch_field_labels_and_descriptions(self) -> None:
        source = "\n".join(
            [
                "fn render() {",
                "    SwitchField::new(",
                '        "onboarding-vim-mode",',
                '        Some("Vim Mode"),',
                '        Some("Coming from Neovim? Use our first-class implementation of Vim Mode".into()),',
                "        toggle_state,",
                "        move |_, _, _| {},",
                "    );",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/onboarding/src/basics_page.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Vim Mode",
                "Coming from Neovim? Use our first-class implementation of Vim Mode",
            },
        )

    def test_extracts_settings_action_links_and_optional_descriptions(self) -> None:
        source = "\n".join(
            [
                "fn page() {",
                "    SettingsPageItem::ActionLink(ActionLink {",
                '        title: "Audio Test".into(),',
                '        description: Some("Test your microphone and speaker setup".into()),',
                '        button_text: "Test Audio".into(),',
                "    });",
                "    SettingsPageItem::SubPageLink(SubPageLink {",
                '        title: "Tool Permissions".into(),',
                '        description: Some("Set up regex patterns to auto-allow, auto-deny, or always request confirmation, for specific tool inputs.".into()),',
                "    });",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_ui/src/page_data.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Audio Test",
                "Test your microphone and speaker setup",
                "Test Audio",
                "Tool Permissions",
                "Set up regex patterns to auto-allow, auto-deny, or always request confirmation, for specific tool inputs.",
            },
        )

    def test_extracts_activity_indicator_content_messages_and_tooltips(self) -> None:
        source = "\n".join(
            [
                "fn content() -> Content {",
                "    Content {",
                '        message: format!("Downloading {}...", name),',
                '        tooltip_message: Some("Directories outside of git repositories and deeper than the `file_scan_depth` setting will be indexed on demand.".to_string()),',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/activity_indicator/src/activity_indicator.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Downloading {}...",
                "Directories outside of git repositories and deeper than the `file_scan_depth` setting will be indexed on demand.",
            },
        )
        self.assertEqual(by_source["Downloading {}..."].call, "Content.message")
        self.assertEqual(
            by_source[
                "Directories outside of git repositories and deeper than the `file_scan_depth` setting will be indexed on demand."
            ].call,
            "Content.tooltip_message",
        )
        self.assertEqual(
            by_source[
                "Directories outside of git repositories and deeper than the `file_scan_depth` setting will be indexed on demand."
            ].kind,
            "tooltip",
        )

    def test_extracts_activity_indicator_dynamic_status_messages(self) -> None:
        source = "\n".join(
            [
                "fn status() {",
                '    write!(&mut message, " + {} more", additional_work_count).unwrap();',
                '    let warning = format!("({server_name}) Warning: ");',
                '    let installing = format!("Installing {extension_id} extension…");',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/activity_indicator/src/activity_indicator.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                " + {} more",
                "({server_name}) Warning: ",
                "Installing {extension_id} extension…",
            },
        )

    def test_content_message_rule_is_scoped_to_activity_indicator(self) -> None:
        source = "\n".join(
            [
                "fn content() -> Content {",
                "    Content {",
                '        message: "protocol payload".to_string(),',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/context_server/src/client.rs",
        )

        self.assertEqual(occurrences, [])

    def test_extracts_picker_placeholder_and_no_matches_text(self) -> None:
        source = "\n".join(
            [
                "impl PickerDelegate for RecentProjectsDelegate {",
                "    fn placeholder_text(&self, _window: &mut Window, _cx: &mut App) -> Arc<str> {",
                '        "Search projects…".into()',
                "    }",
                "    fn no_matches_text(&self, _window: &mut Window, _cx: &mut App) -> Option<SharedString> {",
                "        let text = if self.workspaces.is_empty() {",
                '            "Recently opened projects will show up here"',
                "        } else {",
                '            "No matches"',
                "        };",
                "        Some(text.into())",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/recent_projects/src/recent_projects.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Search projects…",
                "Recently opened projects will show up here",
                "No matches",
            },
        )

    def test_extracts_input_helpers(self) -> None:
        source = "\n".join(
            [
                "fn render() {",
                '    SettingsInputField::new().with_placeholder("Add regex pattern…");',
                '    div().child(input_output_header("Raw Input:".into()));',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_ui/src/pages/tool_permissions_setup.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Add regex pattern…", "Raw Input:"})
        self.assertEqual(by_source["Add regex pattern…"].call, "with_placeholder")
        self.assertEqual(by_source["Raw Input:"].call, "input_output_header")

    def test_extracts_project_picker_headers(self) -> None:
        source = "\n".join(
            [
                "fn update_matches(&mut self) {",
                '    entries.push(ProjectPickerEntry::Header("This Window".into()));',
                '    entries.push(ProjectPickerEntry::Header("Recent Projects".into()));',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/recent_projects/src/recent_projects.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"This Window", "Recent Projects"})
        self.assertEqual(by_source["This Window"].kind, "project_picker_header")

    def test_extracts_search_option_tooltip_labels(self) -> None:
        source = "\n".join(
            [
                "impl SearchOption {",
                "    pub fn label(&self) -> &'static str {",
                "        match self {",
                '            SearchOption::WholeWord => "Match Whole Words",',
                '            SearchOption::CaseSensitive => "Match Case Sensitivity",',
                '            SearchOption::Regex => "Use Regular Expressions",',
                "        }",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/search/src/search.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Match Whole Words",
                "Match Case Sensitivity",
                "Use Regular Expressions",
            },
        )
        self.assertEqual(by_source["Match Whole Words"].call, "SearchOption.label")

    def test_extracts_platform_reveal_in_file_manager_labels(self) -> None:
        source = "\n".join(
            [
                "pub fn reveal_in_file_manager_label(is_remote: bool) -> &'static str {",
                '    if cfg!(target_os = "macos") && !is_remote {',
                '        "Reveal in Finder"',
                '    } else if cfg!(target_os = "windows") && !is_remote {',
                '        "Reveal in File Explorer"',
                "    } else {",
                '        "Reveal in File Manager"',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/ui/src/utils.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Reveal in Finder",
                "Reveal in File Explorer",
                "Reveal in File Manager",
            },
        )
        self.assertEqual(
            by_source["Reveal in File Explorer"].call,
            "reveal_in_file_manager_label",
        )

    def test_extracts_workspace_pane_tab_tooltips(self) -> None:
        source = "\n".join(
            [
                "fn render_tab() {",
                '    end_slot_tooltip_text = "Unpin Tab";',
                '    end_slot_tooltip_text = "Close Tab";',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/workspace/src/pane.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Unpin Tab", "Close Tab"})
        self.assertEqual(by_source["Close Tab"].kind, "tab_tooltip")

    def test_extracts_workspace_pane_dirty_buffer_prompt(self) -> None:
        source = "\n".join(
            [
                "fn dirty_message_for(buffer_path: Option<ProjectPath>, path_style: PathStyle) -> String {",
                '    const CONFLICT_MESSAGE: &str = "This file has changed on disk since you started editing it. Do you want to overwrite it?";',
                '    const DELETED_MESSAGE: &str = "This file has been deleted on disk since you started editing it. Do you want to recreate it?";',
                "    match path {",
                "        Some(path) => format!(",
                '            "{} contains unsaved edits. Do you want to save it?",',
                "            MarkdownInlineCode(path.as_str())",
                "        ),",
                '        None => "This buffer contains unsaved edits. Do you want to save it?".to_string(),',
                "    }",
                "}",
                "#[cfg(test)]",
                "fn test_dirty_message_for_without_path() {",
                '    assert_eq!(dirty_message_for(None), "This buffer contains unsaved edits. Do you want to save it?");',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/workspace/src/pane.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "This file has changed on disk since you started editing it. Do you want to overwrite it?",
                "This file has been deleted on disk since you started editing it. Do you want to recreate it?",
                "{} contains unsaved edits. Do you want to save it?",
                "This buffer contains unsaved edits. Do you want to save it?",
            },
        )
        self.assertEqual(
            by_source["{} contains unsaved edits. Do you want to save it?"].kind,
            "prompt_message",
        )
        self.assertEqual(
            by_source["This buffer contains unsaved edits. Do you want to save it?"].call,
            "dirty_message_for",
        )
        self.assertEqual(
            sum(
                occurrence.source
                == "This buffer contains unsaved edits. Do you want to save it?"
                for occurrence in occurrences
            ),
            1,
        )

    def test_extracts_git_diff_multibuffer_empty_states(self) -> None:
        cases = {
            "crates/git_ui/src/branch_diff.rs": "No changes",
            "crates/git_ui/src/project_diff.rs": "No uncommitted changes",
            "crates/git_ui/src/staged_diff.rs": "No staged changes",
            "crates/git_ui/src/unstaged_diff.rs": "No unstaged changes",
        }

        for relative_path, label in cases.items():
            with self.subTest(relative_path=relative_path):
                source = "\n".join(
                    [
                        "fn build_diff() {",
                        "    DiffMultibuffer::new(",
                        '        "internal diff id",',
                        "        Capability::ReadWrite,",
                        f'        "{label}",',
                        "        configure_editor,",
                        "    );",
                        "}",
                    ]
                )

                occurrences = extract_ui_strings_from_source(source, relative_path)

                self.assertEqual([occurrence.source for occurrence in occurrences], [label])
                self.assertEqual(occurrences[0].kind, "empty_state")
                self.assertEqual(occurrences[0].call, "DiffMultibuffer::new")

        wrong_path = extract_ui_strings_from_source(
            'DiffMultibuffer::new(diff, capability, "No changes", configure);',
            "crates/example/src/lib.rs",
        )
        self.assertEqual(wrong_path, [])

    def test_extracts_project_empty_state_panel_labels(self) -> None:
        source = "\n".join(
            [
                "fn render_empty_state(focus_handle: FocusHandle, cx: &mut App) {",
                "    ProjectEmptyState::new(",
                '        "Project Panel",',
                "        focus_handle.clone(),",
                "        KeyBinding::for_action(&workspace::Open::default(), cx),",
                "    );",
                '    ProjectEmptyState::new("Threads Sidebar", focus_handle, key_binding);',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/project_panel/src/project_panel.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Project Panel", "Threads Sidebar"})
        self.assertEqual(by_source["Project Panel"].kind, "project_empty_state_label")
        self.assertEqual(by_source["Threads Sidebar"].call, "ProjectEmptyState::new")

    def test_extracts_project_panel_unsaved_delete_warnings(self) -> None:
        source = "\n".join(
            [
                "fn build_removal_prompt(dirty_buffers: usize) {",
                '    let prompt = format!("Discard changes to {}?", file_name);',
                "    let (message_start, confirmation_label, detail) = match kind {",
                '        RemovalKind::Trash => ("Do you want to trash", "Trash", None),',
                "        RemovalKind::Delete => (",
                '            "Are you sure you want to permanently delete",',
                '            "Delete",',
                '            Some("This cannot be undone."),',
                "        ),",
                "    };",
                '    [name] => format!("{message_start} {}?", MarkdownInlineCode(name.as_ref())),',
                '    message.push_str("\\n\\nIt has unsaved changes, which will be lost.");',
                '    message.push_str("\\n\\n1 of these has unsaved changes, which will be lost.");',
                "        format!(",
                '            "\\n\\n{dirty_buffers} of these have unsaved changes, which will be lost."',
                "        )",
                '    listed_names.push(".. 1 file not shown".into());',
                '    listed_names.push(format!(".. {omitted_count} files not shown"));',
                "    format!(",
                '        "{message_start} the following {} files?\\n{}",',
                "        file_paths.len(),",
                "        names.join(\"\\n\")",
                "    );",
                "    let prompt_message = format!(",
                "        concat!(",
                '            "A file or folder with name {} ",',
                '            "already exists in the destination folder. ",',
                '            "Do you want to replace it?"',
                "        ),",
                "        filename",
                "    );",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/project_panel/src/project_panel.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "A file or folder with name {} ",
                "Do you want to trash",
                "Are you sure you want to permanently delete",
                "Discard changes to {}?",
                "already exists in the destination folder. ",
                "Do you want to replace it?",
                "{message_start} {}?",
                "{message_start} the following {} files?\n{}",
                "\n\nIt has unsaved changes, which will be lost.",
                "\n\n1 of these has unsaved changes, which will be lost.",
                "\n\n{dirty_buffers} of these have unsaved changes, which will be lost.",
                ".. 1 file not shown",
                ".. {omitted_count} files not shown",
                "This cannot be undone.",
            },
        )

    def test_extracts_agent_dirty_buffer_permission_messages(self) -> None:
        source = "\n".join(
            [
                "fn authorize_dirty_buffer(kind: DirtyBufferPromptKind) {",
                "    let (message, options) = match kind {",
                "        DirtyBufferPromptKind::Edit => (",
                '            "This file has unsaved changes. Do you want to save or discard them \\',
                '             before the agent continues editing?"',
                "                .to_string(),",
                "            vec![],",
                "        ),",
                "        DirtyBufferPromptKind::Overwrite => (",
                '            "This file has unsaved changes and the agent wants to overwrite it.".to_string(),',
                "            vec![],",
                "        ),",
                "    };",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent/src/tools/tool_permissions.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "This file has unsaved changes. Do you want to save or discard them before the agent continues editing?",
                "This file has unsaved changes and the agent wants to overwrite it.",
            },
        )

    def test_extracts_tool_permission_tool_info_strings(self) -> None:
        source = "\n".join(
            [
                'const HARDCODED_RULES_DESCRIPTION: &str =',
                '    "`rm -rf` commands are always blocked";',
                'const SETTINGS_DISCLAIMER: &str = "Note: custom tool permissions only apply to the Zed native agent.";',
                "const TOOLS: &[ToolInfo] = &[",
                "    ToolInfo {",
                '        id: "terminal",',
                '        name: "Terminal",',
                '        description: "Commands executed in the terminal",',
                '        regex_explanation: "Patterns are matched against each command in the input.",',
                "    },",
                "];",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_ui/src/pages/tool_permissions_setup.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "`rm -rf` commands are always blocked",
                "Note: custom tool permissions only apply to the Zed native agent.",
                "Terminal",
                "Commands executed in the terminal",
                "Patterns are matched against each command in the input.",
            },
        )
        self.assertEqual(by_source["Terminal"].kind, "tool_permission_tool_name")
        self.assertEqual(
            by_source["Patterns are matched against each command in the input."].call,
            "ToolInfo.regex_explanation",
        )

    def test_extracts_tool_permission_rule_section_strings(self) -> None:
        source = "\n".join(
            [
                'parts.push("1 rule".to_string());',
                'parts.push(format!("{} rules", rule_count));',
                'parts.push(format!("{} invalid", invalid_count));',
                "render_rule_section(",
                '    "terminal",',
                '    "Always Deny",',
                '    "If any of these regexes match, the tool action will be denied.",',
                "    ToolPermissionMode::Deny,",
                ");",
                'ToolPermissionMode::Deny => ("Always Deny", Color::Error),',
                '"always_deny" => "Always Deny",',
                'Some(',
                '    "A pattern with that name already exists in this rule list."',
                '        .to_string(),',
                ')',
                'format!("Invalid regex: {err}. Pattern saved but will block this tool until fixed or removed.")',
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_ui/src/pages/tool_permissions_setup.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "1 rule",
                "{} rules",
                "{} invalid",
                "Always Deny",
                "If any of these regexes match, the tool action will be denied.",
                "A pattern with that name already exists in this rule list.",
                "Invalid regex: {err}. Pattern saved but will block this tool until fixed or removed.",
            },
        )
        always_deny_kinds = {
            occurrence.kind for occurrence in occurrences if occurrence.source == "Always Deny"
        }
        self.assertIn("tool_permission_rule_section_title", always_deny_kinds)
        self.assertIn("tool_permission_rule_type_label", always_deny_kinds)
        self.assertEqual(
            by_source["If any of these regexes match, the tool action will be denied."].kind,
            "tool_permission_rule_section_description",
        )

    def test_extracts_settings_enum_variant_dropdown_labels(self) -> None:
        source = "\n".join(
            [
                "#[derive(",
                "    Clone,",
                "    strum::VariantArray,",
                "    strum::VariantNames,",
                ")]",
                "pub enum ThinkingBlockDisplay {",
                "    Auto,",
                "    Preview,",
                "    AlwaysExpanded,",
                '    #[strum(serialize = "Custom Label")]',
                "    CustomLabel,",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_content/src/agent.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {"Auto", "Preview", "Always Expanded", "Custom Label"},
        )
        self.assertEqual(by_source["Always Expanded"].kind, "settings_enum_variant_label")
        self.assertEqual(by_source["Custom Label"].line, 10)

    def test_extracts_settings_enum_labels_with_zed_dropdown_title_case(self) -> None:
        source = "\n".join(
            [
                "#[derive(",
                "    strum::VariantArray,",
                "    strum::VariantNames,",
                ")]",
                "pub enum EditPredictionPromptFormatContent {",
                "    Zeta2_1,",
                "    CodeGemma,",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_content/src/language.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Zeta2 1", "Code Gemma"},
        )

    def test_extracts_settings_enum_discriminant_dropdown_labels(self) -> None:
        source = "\n".join(
            [
                "#[derive(",
                "    Clone,",
                "    strum::EnumDiscriminants,",
                ")]",
                "#[strum_discriminants(derive(strum::VariantArray, strum::VariantNames))]",
                "pub enum AutosaveSetting {",
                "    Off,",
                "    AfterDelay { milliseconds: DelayMs },",
                '    #[strum_discriminants(strum(serialize = "On Window Change"))]',
                "    OnWindowChange,",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_content/src/workspace.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Off", "After Delay", "On Window Change"})
        self.assertEqual(by_source["After Delay"].kind, "settings_enum_discriminant_label")
        self.assertEqual(by_source["On Window Change"].line, 9)

    def test_extracts_tool_permission_display_labels(self) -> None:
        source = "\n".join(
            [
                "impl std::fmt::Display for ToolPermissionMode {",
                "    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {",
                "        match self {",
                '            ToolPermissionMode::Allow => write!(f, "Allow"),',
                '            ToolPermissionMode::Deny => write!(f, "Deny"),',
                '            ToolPermissionMode::Confirm => write!(f, "Confirm"),',
                "        }",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_content/src/agent.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Allow", "Deny", "Confirm"})
        self.assertEqual(by_source["Confirm"].call, "ToolPermissionMode.display")

    def test_extracts_agent_message_editor_placeholder(self) -> None:
        source = "\n".join(
            [
                "fn render() {",
                "    MessageEditor::new(",
                '        "Edit message － @ to include context",',
                "    );",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/entry_view_state.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Edit message － @ to include context"},
        )

    def test_extracts_toggleable_entries_and_tooltip_format_bindings(self) -> None:
        source = "\n".join(
            [
                "fn render(menu: ContextMenu, dock: Dock) {",
                '    menu.toggleable_entry("Vim Mode", enabled, IconPosition::Start, None, move |_, _| {});',
                '    menu.toggleable_entry(format!("Dock {}", dock.position.label()), selected, IconPosition::Start, None, move |_, _| {});',
                "    let (action, tooltip) = if active {",
                "        let action = dock.toggle_action();",
                '        let tooltip: SharedString = format!("Close {} Dock", dock.position.label()).into();',
                "        (action, tooltip)",
                "    } else {",
                "        (entry.panel.toggle_action(window, cx), icon_tooltip.into())",
                "    };",
                "    let focus_handle = dock.focus_handle(cx);",
                "    let icon_label = entry.panel.icon_label(window, cx);",
                '    IconButton::new("close-dock", IconName::Close).tooltip(Tooltip::for_action(tooltip.clone(), &*action, cx));',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/workspace/src/dock.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Vim Mode", "Dock {}", "Close {} Dock"},
        )

    def test_extracts_dock_position_labels_used_in_dynamic_tooltips(self) -> None:
        source = "\n".join(
            [
                "impl DockPosition {",
                "    fn label(&self) -> &'static str {",
                "        match self {",
                '            Self::Left => "Left",',
                '            Self::Bottom => "Bottom",',
                '            Self::Right => "Right",',
                "        }",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/workspace/src/dock.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Left", "Bottom", "Right"},
        )

    def test_extracts_extension_provides_labels(self) -> None:
        source = "\n".join(
            [
                "pub(crate) fn extension_provides_label(provides: ExtensionProvides) -> &'static str {",
                "    match provides {",
                '        ExtensionProvides::Themes => "Themes",',
                '        ExtensionProvides::IconThemes => "Icon Themes",',
                '        ExtensionProvides::Languages => "Languages",',
                '        ExtensionProvides::Grammars => "Grammars",',
                '        ExtensionProvides::LanguageServers => "Language Servers",',
                '        ExtensionProvides::ContextServers => "MCP Servers",',
                '        ExtensionProvides::AgentServers => "Agent Servers",',
                '        ExtensionProvides::SlashCommands => "Slash Commands",',
                '        ExtensionProvides::IndexedDocsProviders => "Indexed Docs Providers",',
                '        ExtensionProvides::Snippets => "Snippets",',
                '        ExtensionProvides::DebugAdapters => "Debug Adapters",',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/extensions_ui/src/components/extension_card.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Themes",
                "Icon Themes",
                "Languages",
                "Grammars",
                "Language Servers",
                "MCP Servers",
                "Agent Servers",
                "Slash Commands",
                "Indexed Docs Providers",
                "Snippets",
                "Debug Adapters",
            },
        )
        self.assertEqual(by_source["MCP Servers"].call, "extension_provides_label")

    def test_extracts_keybinding_hint_suffixes(self) -> None:
        source = "\n".join(
            [
                "fn render(focused: bool, cx: &mut App) {",
                "    let focus_keybind_label = if focused {",
                '        "Focus Content"',
                "    } else {",
                '        "Focus Navbar"',
                "    };",
                "    KeybindingHint::new(kb, bg).suffix(focus_keybind_label);",
                '    KeybindingHint::new(close_kb, bg).suffix("Cancel");',
                '    tempfile::Builder::new().suffix(".png");',
                '    "ignored".strip_suffix("ed");',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_ui/src/settings_ui.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Focus Content", "Focus Navbar", "Cancel"},
        )

    def test_extracts_git_diff_titles_and_paths(self) -> None:
        multi_diff_source = "\n".join(
            [
                "impl MultiDiffView {",
                "    fn title(&self) -> SharedString {",
                "        let suffix = if self.file_count == 1 {",
                '            "1 file".to_string()',
                "        } else {",
                '            format!("{} files", self.file_count)',
                "        };",
                '        format!("Diff ({suffix})").into()',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            multi_diff_source,
            relative_path="crates/git_ui/src/multi_diff_view.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"1 file", "{} files", "Diff ({suffix})"},
        )

        text_diff_source = "\n".join(
            [
                "fn new() -> Self {",
                "    Self {",
                '        title: format!("Clipboard ↔ {selection_location_title}").into(),',
                '        path: Some(format!("Clipboard ↔ {selection_location_path}").into()),',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            text_diff_source,
            relative_path="crates/git_ui/src/text_diff_view.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Clipboard ↔ {selection_location_title}",
                "Clipboard ↔ {selection_location_path}",
            },
        )

    def test_extracts_inline_prompt_dynamic_tooltips(self) -> None:
        source = "\n".join(
            [
                "impl GenerationMode {",
                "    fn tooltip_interrupt(self) -> &'static str {",
                "        match self {",
                '            GenerationMode::Generate => "Interrupt Generation",',
                '            GenerationMode::Transform => "Interrupt Transform",',
                "        }",
                "    }",
                "}",
                "fn render(mode: GenerationMode, cx: &mut App) {",
                "    Tooltip::with_meta(",
                "        mode.tooltip_interrupt(),",
                "        Some(&menu::Cancel),",
                "        \"Changes won't be discarded\",",
                "        cx,",
                "    );",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/inline_prompt_editor.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Interrupt Generation",
                "Interrupt Transform",
                "Changes won't be discarded",
            },
        )

    def test_extracts_language_selector_current_suffix(self) -> None:
        occurrences = extract_ui_strings_from_source(
            'label.push_str(" (current)");',
            relative_path="crates/language_selector/src/language_selector.rs",
        )

        self.assertEqual({occurrence.source for occurrence in occurrences}, {" (current)"})

    def test_extracts_tab_context_menu_action_labels(self) -> None:
        terminal = extract_ui_strings_from_source(
            '            vec![("Rename".into(), Box::new(RenameTerminal))]',
            relative_path="crates/terminal_view/src/terminal_view.rs",
        )
        editor = extract_ui_strings_from_source(
            "\n".join(
                [
                    "            actions.push((",
                    '                "Open Markdown Preview".into(),',
                    "                Box::new(OpenMarkdownPreview) as Box<dyn gpui::Action>,",
                    "            ));",
                ]
            ),
            relative_path="crates/editor/src/items.rs",
        )

        self.assertEqual({occurrence.source for occurrence in terminal}, {"Rename"})
        self.assertEqual(
            {occurrence.kind for occurrence in terminal}, {"context_menu_action"}
        )
        self.assertEqual(
            {occurrence.source for occurrence in editor}, {"Open Markdown Preview"}
        )

    def test_ignores_tab_context_menu_tuples_outside_their_files(self) -> None:
        occurrences = extract_ui_strings_from_source(
            '            vec![("Rename".into(), Box::new(RenameTerminal))]',
            relative_path="crates/other/src/other.rs",
        )

        self.assertEqual(occurrences, [])

    def test_extracts_rust_task_template_labels(self) -> None:
        source = "\n".join(
            [
                "fn templates() {",
                "    TaskTemplate {",
                "        label: format!(",
                '            "Check (package: {})",',
                "            RUST_PACKAGE_TASK_VARIABLE.template_value(),",
                "        ),",
                "    };",
                "    TaskTemplate {",
                '        label: "Clean".into(),',
                "    };",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/languages/src/rust.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Check (package: {})", "Clean"},
        )

    def test_extracts_git_prompts_tabs_and_remote_statuses(self) -> None:
        git_panel_source = "\n".join(
            [
                "fn render(window: &mut Window, cx: &mut Context<Self>) {",
                '    let prompt = prompt("Trash these files?", Some(&details), window, cx);',
                "    let prompt = window.prompt(",
                "        PromptLevel::Warning,",
                '        &format!("Are you sure you want to discard changes to {}?", path),',
                "        None,",
                '        &["Discard Changes", "Cancel"],',
                "        cx,",
                "    );",
                "    picker_prompt::prompt(",
                '        "Pick which remote to fetch",',
                "        remotes,",
                "        workspace,",
                "        window,",
                "        cx,",
                "    );",
                '    let (tooltip_label, icon) = ("Add co-authored-by", IconName::UserCheck);',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            git_panel_source,
            relative_path="crates/git_ui/src/git_panel.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Trash these files?",
                "Are you sure you want to discard changes to {}?",
                "Discard Changes",
                "Cancel",
                "Pick which remote to fetch",
                "Add co-authored-by",
            },
        )

        remote_output_source = "\n".join(
            [
                "fn format_output() {",
                '    SuccessMessage { message: "Fetch: Already up to date".into(), style };',
                '    let message = format!("Synchronized with {}", remote.name);',
                '    let message = "Push: Everything is up-to-date".to_string();',
                '    let hint = PullRequestHint { needle: "Create a pull request", label: "Create Pull Request", kind };',
                '    let expected = PullRequestLink { label: "Test link label", url, kind };',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            remote_output_source,
            relative_path="crates/git_ui/src/remote_output.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Fetch: Already up to date",
                "Synchronized with {}",
                "Push: Everything is up-to-date",
                "Create Pull Request",
            },
        )

    def test_extracts_git_picker_and_commit_fallbacks(self) -> None:
        self.assertEqual(
            {
                occurrence.source
                for occurrence in extract_ui_strings_from_source(
                    'GitPickerTab::Branches => "Branches",\nGitPickerTab::Stashes => "Stashes",',
                    relative_path="crates/git_ui/src/git_picker.rs",
                )
            },
            {"Branches", "Stashes"},
        )

        self.assertEqual(
            {
                occurrence.source
                for occurrence in extract_ui_strings_from_source(
                    'blame.author.unwrap_or("<no name>".to_string());\nmessage.unwrap_or("<no commit message>".into_any());',
                    relative_path="crates/git_ui/src/commit_tooltip.rs",
                )
            },
            {"<no name>", "<no commit message>"},
        )

    def test_extracts_keymap_empty_states_headers_and_warnings(self) -> None:
        source = "\n".join(
            [
                "fn render_no_matches_hint(&self) {",
                '    "No conflicting keybinds found"',
                '    "No matches found for the provided query"',
                "}",
                'Table::new(COLS).header(vec!["", "Action", "Arguments", "Keystrokes", "Context", "Source"]);',
                ".map(add_filter(",
                '    "No Action",',
                "));",
                'anyhow::ensure!(!new_keystrokes.is_empty(), "Keystrokes cannot be empty");',
                'parse(&context).context("Failed to parse key context")?;',
                'format!("Your keybind would conflict with the \\"{}\\" action", name);',
                '"Your keybind would conflict with other actions".to_string();',
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/keymap_editor/src/keymap_editor.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "No conflicting keybinds found",
                "No matches found for the provided query",
                "Action",
                "Arguments",
                "Keystrokes",
                "Context",
                "Source",
                "No Action",
                "Keystrokes cannot be empty",
                "Failed to parse key context",
                'Your keybind would conflict with the "{}" action',
                "Your keybind would conflict with other actions",
            },
        )

    def test_unwrap_or_fallbacks_are_scoped_to_placeholders(self) -> None:
        source = "\n".join(
            [
                "fn render(name: Option<&str>, provider: Option<SharedString>, suggested: Option<SharedString>) {",
                '    div().child(name.unwrap_or("<no name>").to_string());',
                '    DropdownMenu::new("provider", provider.unwrap_or("No provider set".into()), None);',
                '    let placeholder_text = suggested.unwrap_or("Enter commit message".into());',
                "    editor.set_placeholder_text(&placeholder_text, window, cx);",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui/src/git_panel.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Enter commit message"},
        )

    def test_extracts_panel_icon_tooltips(self) -> None:
        source = "\n".join(
            [
                "impl Panel for GitPanel {",
                "    fn icon_tooltip(&self, _window: &Window, _cx: &App) -> Option<&'static str> {",
                '        Some("Git Panel")',
                "    }",
                "}",
                "impl Panel for DebuggerPanel {",
                "    fn icon_tooltip(&self, _window: &Window, cx: &App) -> Option<&'static str> {",
                "        if enabled(cx) {",
                '            Some("Debug Panel")',
                "        } else {",
                "            None",
                "        }",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui/src/git_panel.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Git Panel", "Debug Panel"})
        self.assertEqual(by_source["Git Panel"].call, "icon_tooltip")
        self.assertEqual(by_source["Git Panel"].kind, "panel_tooltip")

    def test_extracts_settings_user_file_display_name(self) -> None:
        source = "\n".join(
            [
                "impl SettingsWindow {",
                "    pub(crate) fn display_name(&self, file: &SettingsUiFile) -> Option<String> {",
                "        match file {",
                '            SettingsUiFile::User => Some("User".to_string()),',
                '            SettingsUiFile::Project(_) => Some("{}{}{}".to_string()),',
                "        }",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_ui/src/settings_ui.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"User"},
        )

    def test_extracts_zed_1_9_sandbox_settings_page_literals(self) -> None:
        source = "\n".join(
            [
                'const SANDBOX_DISCLAIMER: &str = "Customize how the sandbox for the agents tool should behave.";',
                'const DOMAINS_DESCRIPTION: &str = "Each entry is an exact domain (github.com) or a leading-*. subdomain wildcard (*.npmjs.org). IP addresses and local domains are not allowed.";',
                'const WRITE_PATHS_DESCRIPTION: &str =',
                '    "Each entry must be an absolute path and grants write access to the whole subtree.";',
                "fn render() {",
                '    render_list_section("Allowed Domains", DOMAINS_DESCRIPTION, rows, add_input, border);',
                '    render_list_section("Writable Paths", WRITE_PATHS_DESCRIPTION, rows, add_input, border);',
                "}",
                "fn canonicalize_host(error: HostPatternError) -> Result<String, String> {",
                "    match error {",
                '        HostPatternError::Empty => "Domain cannot be empty.".to_string(),',
                '        HostPatternError::IpLiteral(_) => "IP addresses and local domains aren\'t allowed; enter a domain like github.com.".to_string(),',
                '        HostPatternError::InvalidWildcard(_) => "Wildcards are only allowed as a leading label, e.g. *.github.com.".to_string(),',
                '        HostPatternError::Invalid { .. } => "Not a valid domain. Use a domain like github.com or *.npmjs.org.".to_string(),',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_ui/src/pages/sandbox_settings.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Customize how the sandbox for the agents tool should behave.",
                "Each entry is an exact domain (github.com) or a leading-*. subdomain wildcard (*.npmjs.org). IP addresses and local domains are not allowed.",
                "Each entry must be an absolute path and grants write access to the whole subtree.",
                "Allowed Domains",
                "Writable Paths",
                "Domain cannot be empty.",
                "IP addresses and local domains aren't allowed; enter a domain like github.com.",
                "Wildcards are only allowed as a leading label, e.g. *.github.com.",
                "Not a valid domain. Use a domain like github.com or *.npmjs.org.",
            },
        )
        self.assertEqual(by_source["Allowed Domains"].kind, "settings_list_section_title")
        self.assertEqual(
            by_source["Domain cannot be empty."].kind,
            "settings_form_validation",
        )

    def test_extracts_zed_1_9_helper_forwarded_ui_literals(self) -> None:
        cases = [
            (
                "crates/agent_ui/src/conversation_view/thread_search_bar.rs",
                "\n".join(
                    [
                        "fn render() {",
                        '    nav_button("thread-search-prev", IconName::ChevronLeft, false, "Previous Match", &SelectPreviousThreadMatch, focus);',
                        '    nav_button("thread-search-next", IconName::ChevronRight, false, "Next Match", &SelectNextThreadMatch, focus);',
                        '    nav_button("thread-search-dismiss", IconName::Close, false, "Close Search", &DismissThreadSearch, focus);',
                        "}",
                    ]
                ),
                {"Previous Match", "Next Match", "Close Search"},
            ),
            (
                "crates/recent_projects/src/remote_servers.rs",
                "\n".join(
                    [
                        "fn render_match(&self) {",
                        '    self.render_action_item(ix, IconName::Plus, "Connect SSH Server", selected);',
                        '    self.render_action_item(ix, IconName::Plus, "Connect Dev Container", selected);',
                        '    self.render_action_item(ix, IconName::Plus, "Add WSL Distro", selected);',
                        '    self.render_action_item(ix, IconName::Plus, "Open Folder", selected);',
                        '    self.render_action_item(ix, IconName::Settings, "View Server Options", selected);',
                        "}",
                    ]
                ),
                {
                    "Connect SSH Server",
                    "Connect Dev Container",
                    "Add WSL Distro",
                    "Open Folder",
                    "View Server Options",
                },
            ),
            (
                "crates/editor/src/editor.rs",
                "\n".join(
                    [
                        "fn add_edit_breakpoint_block(&mut self, edit_action: BreakpointPromptEditAction) {",
                        "    let placeholder_text = match edit_action {",
                        '        BreakpointPromptEditAction::Log => "Message to log when a breakpoint is hit. Expressions within {} are interpolated.",',
                        '        BreakpointPromptEditAction::Condition => "Condition when a breakpoint is hit. Expressions within {} are interpolated.",',
                        '        BreakpointPromptEditAction::HitCondition => "How many breakpoint hits to ignore",',
                        "    };",
                        "    self.add_edit_block(anchor, base_text, placeholder_text, confirm, cancel, window, cx);",
                        "}",
                    ]
                ),
                {
                    "Message to log when a breakpoint is hit. Expressions within {} are interpolated.",
                    "Condition when a breakpoint is hit. Expressions within {} are interpolated.",
                    "How many breakpoint hits to ignore",
                },
            ),
        ]

        for relative_path, source, expected in cases:
            with self.subTest(relative_path=relative_path):
                occurrences = extract_ui_strings_from_source(source, relative_path=relative_path)
                self.assertEqual({occurrence.source for occurrence in occurrences}, expected)

    def test_extracts_zed_1_9_const_placeholders_and_picker_labels(self) -> None:
        cases = [
            (
                "crates/search/src/search.rs",
                "\n".join(
                    [
                        'const REPLACE_PLACEHOLDER: &str = "Replace in project…";',
                        'const INCLUDE_PLACEHOLDER: &str = "Include: e.g. src/**/*.rs";',
                        'const EXCLUDE_PLACEHOLDER: &str = "Exclude: e.g. vendor/*, *.lock";',
                    ]
                ),
                {
                    "Replace in project…",
                    "Include: e.g. src/**/*.rs",
                    "Exclude: e.g. vendor/*, *.lock",
                },
            ),
            (
                "crates/file_finder/src/file_finder.rs",
                "\n".join(
                    [
                        'message.push_plain("Create file ");',
                        'let actions = vec!["Split…", "Left", "Right", "Up", "Down", "Open File"];',
                    ]
                ),
                {"Create file ", "Split…", "Left", "Right", "Up", "Down", "Open File"},
            ),
            (
                "crates/search/src/text_finder/delegate.rs",
                'let actions = vec!["Split…", "Left", "Right", "Up", "Down", "Open File", "Open as Tab"];',
                {"Split…", "Left", "Right", "Up", "Down", "Open File", "Open as Tab"},
            ),
            (
                "crates/picker/src/preview.rs",
                'message.push_plain("No results to preview");',
                {"No results to preview"},
            ),
        ]

        for relative_path, source, expected in cases:
            with self.subTest(relative_path=relative_path):
                occurrences = extract_ui_strings_from_source(source, relative_path=relative_path)
                self.assertEqual({occurrence.source for occurrence in occurrences}, expected)

    def test_extracts_zed_1_9_agent_permission_labels_from_local_bindings(self) -> None:
        source = "\n".join(
            [
                "fn authorize(&self, cx: &mut App) {",
                "    let allow_thread_label = if self.is_subagent(cx) {",
                '        "Allow for this subagent"',
                "    } else {",
                '        "Allow for this thread"',
                "    };",
                "    let options = acp_thread::PermissionOptions::Flat(vec![",
                "        acp::PermissionOption::new(id, allow_thread_label, acp::PermissionOptionKind::AllowAlways),",
                "    ]);",
                "}",
                "fn authorize_fallback(&self, cx: &mut App) {",
                "    let allow_thread_label = if self.is_subagent(cx) {",
                '        "Run without sandbox for this subagent"',
                "    } else {",
                '        "Run without sandbox for this thread"',
                "    };",
                "    let options = acp_thread::PermissionOptions::Flat(vec![",
                "        acp::PermissionOption::new(id, allow_thread_label, acp::PermissionOptionKind::AllowAlways),",
                "    ]);",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent/src/thread.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Allow for this subagent",
                "Allow for this thread",
                "Run without sandbox for this subagent",
                "Run without sandbox for this thread",
            },
        )

    def test_extracts_accessibility_labels_and_notification_fluent_copy(self) -> None:
        source = "\n".join(
            [
                "fn render() {",
                '    IconButton::new("reset", IconName::Undo).aria_label("Reset to Default");',
                '    h_flex().role(Role::Group).aria_label("Settings Content");',
                '    MessageNotification::new("You can add `zed` to your PATH manually.", cx)',
                '        .with_title("Couldn\'t install the Zed CLI")',
                '        .more_info_message("Show me how");',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/install_cli/src/install_cli_binary.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Reset to Default",
                "Settings Content",
                "You can add `zed` to your PATH manually.",
                "Couldn't install the Zed CLI",
                "Show me how",
            },
        )
        self.assertEqual(by_source["Reset to Default"].kind, "accessibility_label")
        self.assertEqual(by_source["Couldn't install the Zed CLI"].kind, "notification_title")

    def test_local_tuple_binding_resolution_uses_matching_element_only(self) -> None:
        source = "\n".join(
            [
                "fn render(is_busy: bool) {",
                "    let (button_id, button_label) = if is_busy {",
                '        ("connect", "Connecting…")',
                "    } else {",
                '        ("sign_in", "Sign In with GitHub")',
                "    };",
                "    Button::new(button_id, button_label);",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/collab_ui/src/collab_panel.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Connecting…", "Sign In with GitHub"},
        )

    def test_extracts_nested_contact_tooltip_format_branches(self) -> None:
        source = "\n".join(
            [
                "fn render(online: bool, busy: bool, cx: &mut App) {",
                "    div().tooltip(move |_, cx| {",
                "        let text = if !online {",
                '            format!(" {username} is Offline")',
                "        } else if busy {",
                '            format!(" {username} is on a Call")',
                "        } else {",
                "            let room = ActiveCall::global(cx).read(cx).room();",
                "            if room.is_some() {",
                '                format!("Invite {username} to Join Call")',
                "            } else {",
                '                format!("Call {username}")',
                "            }",
                "        };",
                "        Tooltip::simple(text, cx)",
                "    });",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/collab_ui/src/collab_panel.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                " {username} is Offline",
                " {username} is on a Call",
                "Invite {username} to Join Call",
                "Call {username}",
            },
        )
        self.assertEqual(by_source["Invite {username} to Join Call"].kind, "tooltip")
        self.assertEqual(by_source["Call {username}"].call, "contact_call_tooltip")

    def test_extracts_git_panel_dynamic_labels(self) -> None:
        source = "\n".join(
            [
                "impl GitHeaderEntry {",
                "    pub fn title(&self) -> &'static str {",
                "        match self.header {",
                '            Section::Conflict => "Conflicts",',
                '            Section::Tracked => "Tracked",',
                '            Section::New => "Untracked",',
                "        }",
                "    }",
                "}",
                "impl GitPanel {",
                "    pub fn configure_commit_button(&self, cx: &mut Context<Self>) -> (bool, &'static str) {",
                "        if self.has_unstaged_conflicts() {",
                '            (false, "You must resolve conflicts before committing")',
                "        } else if !self.has_staged_changes() {",
                '            (false, "No changes to commit")',
                "        } else if self.pending_commit.is_some() {",
                '            (false, "Commit in progress")',
                "        } else if !self.has_commit_message(cx) {",
                '            (false, "No commit message")',
                "        } else {",
                "            (true, self.commit_button_title())",
                "        }",
                "    }",
                "    pub fn commit_button_title(&self) -> &'static str {",
                "        if self.amend_pending {",
                '            "Amend Tracked"',
                "        } else {",
                '            "Commit Tracked"',
                "        }",
                "    }",
                "    fn render_panel_header(&self) {",
                "        let (text, action, stage, tooltip) = if all_staged {",
                '            ("Unstage All", UnstageAll.boxed_clone(), false, "git reset")',
                "        } else {",
                '            ("Stage All", StageAll.boxed_clone(), true, "git add --all")',
                "        };",
                "        let change_string = match self.changes_count {",
                '            0 => "No Changes".to_string(),',
                '            1 => "1 Change".to_string(),',
                '            count => format!("{} Changes", count),',
                "        };",
                "        panel_button(change_string);",
                "        panel_filled_button(text);",
                "        Tooltip::for_action_title_in(tooltip, action.as_ref(), &self.focus_handle);",
                "    }",
                "    fn set_placeholder(&self, suggested_commit_message: Option<SharedString>) {",
                '        let placeholder_text = suggested_commit_message.unwrap_or("Enter commit message".into());',
                "        editor.set_placeholder_text(&placeholder_text, window, cx);",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui/src/git_panel.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Conflicts",
                "Tracked",
                "Untracked",
                "You must resolve conflicts before committing",
                "No changes to commit",
                "Commit in progress",
                "No commit message",
                "Amend Tracked",
                "Commit Tracked",
                "Unstage All",
                "Stage All",
                "git reset",
                "git add --all",
                "No Changes",
                "1 Change",
                "{} Changes",
                "Enter commit message",
            },
        )

    def test_extracts_git_panel_tab_labels_passed_to_local_closure(self) -> None:
        source = "\n".join(
            [
                "impl GitPanel {",
                "    fn render_tab_bar(&self, cx: &mut Context<Self>) -> impl IntoElement {",
                "        let tab = |id: ElementId,",
                "                   active: bool,",
                "                   show_changes: bool,",
                "                   label: SharedString,",
                "                   set_active_tab: GitPanelTab| {",
                "            h_flex().child(Label::new(label))",
                "        };",
                "        h_flex()",
                "            .child(tab(",
                '                ElementId::Name("changes-tab".into()),',
                "                active_tab == GitPanelTab::Changes,",
                "                true,",
                '                "Changes".into(),',
                "                GitPanelTab::Changes,",
                "            ))",
                "            .child(tab(",
                '                ElementId::Name("history-tab".into()),',
                "                active_tab != GitPanelTab::Changes,",
                "                false,",
                '                "History".into(),',
                "                GitPanelTab::History,",
                "            ));",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui/src/git_panel.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Changes", "History"})
        self.assertEqual(by_source["Changes"].call, "git_panel_tab")
        self.assertEqual(by_source["History"].kind, "tab_title")

    def test_extracts_git_panel_macro_embedded_labels(self) -> None:
        source = "\n".join(
            [
                "impl GitPanel {",
                "    fn render_uninitialized_ui(&self) -> Vec<AnyElement> {",
                "        vec![",
                "            div()",
                "                .self_stretch()",
                "                .text_center()",
                '                .child("No Git Repositories")',
                "                .into_any_element(),",
                '            panel_filled_button("Initialize Repository")',
                "                .tooltip(Tooltip::for_action_title_in(",
                '                    "git init",',
                "                    &git::Init,",
                "                    &self.focus_handle,",
                "                ))",
                "                .into_any_element(),",
                "        ]",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui/src/git_panel.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"No Git Repositories", "Initialize Repository"},
        )

    def test_extracts_git_remote_button_helpers(self) -> None:
        source = "\n".join(
            [
                "fn render_fetch_button() {",
                "    split_button(",
                "        id,",
                '        "Fetch",',
                "        0,",
                "        0,",
                "        None,",
                "        keybinding_target.clone(),",
                "        move |_, window, cx| {},",
                "        move |_window, cx| {",
                "            git_action_tooltip(",
                '                "Fetch updates from remote",',
                "                &git::Fetch,",
                '                "git fetch",',
                "                keybinding_target.clone(),",
                "                cx,",
                "            )",
                "        },",
                "    )",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui/src/git_ui.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Fetch", "Fetch updates from remote"})
        self.assertEqual(by_source["Fetch"].kind, "button")
        self.assertEqual(by_source["Fetch updates from remote"].kind, "tooltip")

    def test_extracts_settings_fields_inside_macro_token_trees(self) -> None:
        source = "\n".join(
            [
                "fn page() {",
                "    fields: dynamic_variants::<ThemeSelection>().into_iter().map(|variant| {",
                "        vec![SettingItem {",
                '            title: "Mode",',
                '            description: "Choose whether to use the selected light or dark theme or to follow your OS appearance configuration.",',
                "            field: Box::new(SettingField { json_path: Some(\"theme.mode\") }),",
                "            metadata: None,",
                "        }]",
                "    });",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_ui/src/page_data.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Mode",
                "Choose whether to use the selected light or dark theme or to follow your OS appearance configuration.",
            },
        )
        self.assertEqual(by_source["Mode"].kind, "setting_title")

    def test_extracts_announcement_and_update_button_strings(self) -> None:
        source = "\n".join(
            [
                "fn announcement() {",
                "    let mut bullet_items: Vec<SharedString> = Vec::with_capacity(3);",
                '    bullet_items.push(format!("Skills live in {GLOBAL_SKILLS_DIR_DISPLAY}/<name>/SKILL.md").into());',
                '    bullet_items.push("Type / to manually invoke a skill".into());',
                "    if migrated_anything {",
                "        bullet_items.push(",
                '            "The Rules Library is making way for skills: your default rules are now in a global AGENTS.md, and your other rules have been converted to skills".into(),',
                "        );",
                "    }",
                "    Some(AnnouncementContent {",
                '        heading: "Introducing Parallel Agents".into(),',
                '        description:',
                '            "Run multiple threads of your favorite agents simultaneously across projects."',
                '                .into(),',
                "        bullet_items: vec![",
                '            "Use your favorite agents in parallel".into(),',
                "        ],",
                '        primary_action_label: "Try Agentic Layout".into(),',
                '        secondary_action_label: "Read Documentation".into(),',
                '        primary_action_url: "https://delta.dev/".into(),',
                '        secondary_action_url: "https://delta.dev/docs/getting-started".into(),',
                "    });",
                '    Self::new(IconName::Download, "Restart to Update");',
                '    AnnouncementToast::new().heading("Introducing Parallel Agents");',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/auto_update_ui/src/auto_update_ui.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Introducing Parallel Agents",
                "Run multiple threads of your favorite agents simultaneously across projects.",
                "Skills live in {GLOBAL_SKILLS_DIR_DISPLAY}/<name>/SKILL.md",
                "Type / to manually invoke a skill",
                "The Rules Library is making way for skills: your default rules are now in a global AGENTS.md, and your other rules have been converted to skills",
                "Use your favorite agents in parallel",
                "Try Agentic Layout",
                "Read Documentation",
                "Restart to Update",
            },
        )

    def test_extracts_pending_binding_group_count(self) -> None:
        source = '''
fn group_bindings() {
    PendingBindingRow {
        action_name: format!("+{} keybinds", bindings.len()).into(),
        is_group: true,
    };
    ProtocolPayload { action_name: "internal_action" };
}
'''
        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/which_key/src/pending_bindings.rs",
        )
        self.assertEqual([item.source for item in occurrences], ["+{} keybinds"])
        occurrence = occurrences[0]
        self.assertEqual(occurrence.kind, "label")
        self.assertEqual(
            source.encode()[occurrence.start_byte:occurrence.end_byte],
            b'"+{} keybinds"',
        )

    def test_extracts_skills_illustration_source_badge_literals(self) -> None:
        source = "\n".join(
            [
                "fn render() {",
                "    let skill_crease = |label: SharedString, source: SharedString| {",
                "        h_flex()",
                "            .child(Label::new(label))",
                '            .child(Label::new(format!("({source})")));',
                "    };",
                "    div()",
                '        .child(skill_crease("img-gen".into(), "studio".into()))',
                '        .child(skill_crease("frontend-design".into(), "global".into()))',
                '        .child(skill_crease("brainstorming".into(), "global".into()))',
                '        .child(skill_crease("borrow-checker-expert".into(), "zed".into()))',
                '        .child(skill_crease("grill-with-docs".into(), "global".into()))',
                '        .child(skill_crease("video-edit".into(), "studio".into()));',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/ui/src/components/ai/skills_illustration.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "({source})",
                "studio",
                "global",
                "zed",
            },
        )
        self.assertEqual(by_source["global"].call, "skill_crease.source")

    def test_extracts_settings_content_doc_comments_used_as_ui_descriptions(self) -> None:
        source = "\n".join(
            [
                "pub enum SemanticTokens {",
                "    /// Do not request semantic tokens from language servers.",
                "    Off,",
                "    /// Use LSP semantic tokens together with tree-sitter highlighting.",
                "    Combined,",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_content/src/workspace.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Do not request semantic tokens from language servers.",
                "Use LSP semantic tokens together with tree-sitter highlighting.",
            },
        )
        self.assertEqual(
            by_source["Do not request semantic tokens from language servers."].kind,
            "rust_doc_comment",
        )

    def test_extracts_agent_error_callout_helper_text(self) -> None:
        source = "\n".join(
            [
                "fn render(provider: &str) {",
                "    self.render_error_callout(",
                '        "Rate Limit Reached",',
                '        format!("{provider}\'s rate limit was reached. Zed will retry automatically."),',
                "        true,",
                "        true,",
                "        cx,",
                "    );",
                "    let message = Self::provider_by_name(provider, cx)",
                "        .map(|provider| provider.missing_credentials_error_message())",
                '        .unwrap_or_else(|| format!("No credentials are configured for {provider}.").into());',
                '    self.render_error_callout("Credentials Missing", message, false, true, cx);',
                "    let message: SharedString = message.clone().unwrap_or_else(|| {",
                '        format!("{provider} rejected the request due to insufficient permissions.").into()',
                "    });",
                '    self.render_error_callout("Permission Denied", message, false, false, cx);',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/conversation_view/thread_view.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Rate Limit Reached",
                "{provider}'s rate limit was reached. Zed will retry automatically.",
                "No credentials are configured for {provider}.",
                "Credentials Missing",
                "{provider} rejected the request due to insufficient permissions.",
                "Permission Denied",
            },
        )
        self.assertEqual(by_source["Rate Limit Reached"].kind, "callout_title")
        self.assertEqual(
            by_source["{provider}'s rate limit was reached. Zed will retry automatically."].kind,
            "callout_description",
        )

    def test_extracts_settings_dynamic_form_helpers_and_errors(self) -> None:
        source = "\n".join(
            [
                "fn open_form(settings_window: &mut SettingsWindow, transport: McpTransport) {",
                '    let title = if is_edit { "Configure MCP Server" } else { "Add Remote MCP Server" };',
                "    settings_window.push_dynamic_sub_page(",
                "        title,",
                '        "Agent Configuration",',
                '        Some("context_servers"),',
                "        false,",
                "        render_mcp_server_form_page,",
                "        window,",
                "        cx,",
                "    );",
                "}",
                "fn render_form(settings_window: &SettingsWindow) {",
                "    crate::render_settings_item_layout(",
                "        settings_window,",
                '        "Agent Name",',
                '        "Required. A unique name used to identify this agent.",',
                "        control,",
                "        None,",
                "        None,",
                "        None,",
                "        false,",
                "        cx,",
                "    );",
                "    render_form_field(",
                "        settings_window,",
                '        "Server Name",',
                '        "Required. A unique name used to identify this MCP server.",',
                "        &form.name,",
                "        cx,",
                "    );",
                "    render_kv_section(",
                "        settings_window,",
                '        "Headers",',
                '        "HTTP headers sent with each request to the server.",',
                "        &form.headers,",
                "        McpKvKind::Header,",
                "        cx,",
                "    );",
                "}",
                "fn validate(id: &str, label: &str, key: &str) -> Result<(), SharedString> {",
                '    return Err("Server name is required.".into());',
                '    return Err(format!("A server named \\"{}\\" already exists.", id).into());',
                '    return Err(format!("Invalid URL: {error}").into());',
                '    return Err(format!("Duplicate {label} \\"{key}\\".").into());',
                '    return Err("Timeout must be a positive whole number of seconds.".into());',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_ui/src/pages/mcp_servers_page.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertTrue(
            {
                "Configure MCP Server",
                "Add Remote MCP Server",
                "Agent Configuration",
                "Agent Name",
                "Required. A unique name used to identify this agent.",
                "Server Name",
                "Required. A unique name used to identify this MCP server.",
                "Headers",
                "HTTP headers sent with each request to the server.",
                "Server name is required.",
                'A server named "{}" already exists.',
                "Invalid URL: {error}",
                'Duplicate {label} "{key}".',
                "Timeout must be a positive whole number of seconds.",
            }.issubset(by_source)
        )
        self.assertEqual(by_source["Agent Name"].kind, "setting_title")
        self.assertEqual(
            by_source["Required. A unique name used to identify this MCP server."].kind,
            "setting_description",
        )

    def test_extracts_llm_provider_settings_helpers_after_v1_10_shape_change(self) -> None:
        source = "\n".join(
            [
                "fn render_form(form: &LlmProviderForm, cx: &mut Context<SettingsWindow>) {",
                "    render_form_field(",
                '        "Provider Name",',
                '        "A unique name used to identify this provider.",',
                "        &form.provider_name,",
                "        cx,",
                "    );",
                "    render_form_field(",
                '        "Model Name",',
                '        "The model\'s name in the provider\'s API.",',
                "        &model.name,",
                "        cx,",
                "    );",
                "    render_capability_checkbox(",
                '        "supports-tools",',
                "        index,",
                '        "Supports tools",',
                "        model.supports_tools,",
                "        |model, state| model.supports_tools = state,",
                "        cx,",
                "    );",
                '    return Err("Provider Name cannot be empty".into());',
                '    return Err(format!("{name} must be a number").into());',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_ui/src/pages/llm_providers_page.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Provider Name",
                "A unique name used to identify this provider.",
                "Model Name",
                "The model's name in the provider's API.",
                "Supports tools",
                "Provider Name cannot be empty",
                "{name} must be a number",
            },
        )
        self.assertEqual(by_source["Provider Name"].kind, "setting_title")
        self.assertEqual(
            by_source["The model's name in the provider's API."].kind,
            "setting_description",
        )
        self.assertEqual(by_source["Supports tools"].kind, "setting_checkbox_label")
        self.assertEqual(
            by_source["Provider Name cannot be empty"].kind,
            "llm_provider_validation_error",
        )

    def test_extracts_reviewed_ui_helper_arguments(self) -> None:
        source = "\n".join(
            [
                "fn render(focus_handle: FocusHandle) {",
                "    self.render_metric_row(",
                '        "Latency",',
                '        "Time for data to travel to the server",',
                "        value,",
                "        format_ms,",
                "        rate_latency,",
                "    );",
                '    self.render_loading("Connecting Server…");',
                "    render_local_action_button(",
                '        "search",',
                "        IconName::X,",
                "        None,",
                '        "Close Search Bar",',
                "        &CloseSearchBar,",
                "        focus_handle,",
                "    );",
                "    self.render_feature_upsell_banner(",
                '        "Claude Agent support is built-in to Zed!".into(),',
                '        "https://zed.dev/docs/agent".into(),',
                "        false,",
                "        cx,",
                "    );",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/search/src/search_bar.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Latency",
                "Time for data to travel to the server",
                "Connecting Server…",
                "Close Search Bar",
                "Claude Agent support is built-in to Zed!",
            },
        )
        self.assertEqual(by_source["Latency"].kind, "metric_title")
        self.assertEqual(by_source["Close Search Bar"].kind, "tooltip")
        self.assertEqual(
            by_source["Claude Agent support is built-in to Zed!"].call,
            "render_feature_upsell_banner",
        )

    def test_extracts_namespaced_toasts_and_notification_helpers(self) -> None:
        source = "\n".join(
            [
                "fn render(notification_id: NotificationId, cx: &mut App) {",
                "    workspace.show_toast(",
                "        workspace::Toast::new(",
                "            notification_id,",
                '            "Thread copied to clipboard (base64 encoded)",',
                "        )",
                "        .autohide(),",
                "        cx,",
                "    );",
                '    Self::show_deferred_toast(&self.workspace, "No clipboard content available", cx);',
                '    show_etw_notification(cx, "ETW recording cancelled");',
                "    show_etw_notification_with_action(",
                "        cx,",
                '        "ETW recording saved",',
                '        "Show in File Manager",',
                "        move |cx| {},",
                "    );",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/agent_panel.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Thread copied to clipboard (base64 encoded)",
                "No clipboard content available",
                "ETW recording cancelled",
                "ETW recording saved",
                "Show in File Manager",
            },
        )
        self.assertEqual(
            by_source["Thread copied to clipboard (base64 encoded)"].call,
            "Toast::new",
        )
        self.assertEqual(by_source["No clipboard content available"].call, "show_deferred_toast")
        self.assertEqual(by_source["Show in File Manager"].kind, "notification_action")

    def test_extracts_editor_blame_revision_toasts(self) -> None:
        source = "\n".join(
            [
                "fn blame_revision(&mut self, cx: &mut Context<Self>) {",
                '    self.show_blame_revision_toast("No blame entry for this line", cx);',
                '    self.show_blame_revision_toast("Cannot blame revision: the line is not committed", cx);',
                '    self.show_blame_revision_toast("Already blaming at this revision", cx);',
                '    self.show_blame_revision_toast("No previous revision for this line", cx);',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/editor/src/git.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "No blame entry for this line",
                "Cannot blame revision: the line is not committed",
                "Already blaming at this revision",
                "No previous revision for this line",
            },
        )
        self.assertTrue(all(item.kind == "toast" for item in by_source.values()))
        self.assertTrue(
            all(item.call == "show_blame_revision_toast" for item in by_source.values())
        )

    def test_extracts_agent_tool_initial_titles_without_json_lookup_keys(self) -> None:
        source = "\n".join(
            [
                "fn initial_title(&self, input: Result<Self::Input, serde_json::Value>, _cx: &mut App) -> SharedString {",
                "    match input {",
                "        Ok(input) => {",
                "            let page = input.page();",
                "            let regex_str = MarkdownInlineCode(&input.regex);",
                '            format!("Get page {page} of search results for regex {regex_str}")',
                "        }",
                "        Err(value) => value",
                '            .get("label")',
                "            .and_then(|v| v.as_str())",
                "            .map(|s| SharedString::from(s.to_owned()))",
                '            .unwrap_or_else(|| "Search with regex".into()),',
                "    }",
                "    .into()",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent/src/tools/grep_tool.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Get page {page} of search results for regex {regex_str}",
                "Search with regex",
            },
        )
        self.assertNotIn("label", by_source)
        self.assertEqual(
            by_source["Get page {page} of search results for regex {regex_str}"].call,
            "initial_title",
        )

    def test_extracts_ask_user_tool_visible_form_copy_only(self) -> None:
        source = "\n".join(
            [
                "fn update(selected: &str) {",
                '    let _ = format!("Answered: {selected}");',
                '    let _ = acp::StringPropertySchema::new().title("Choose an option");',
                '    let title = if options.is_empty() { "Your answer" } else { "Or type your own answer" };',
                '    let model_error = "The user declined to answer the question.";',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent/src/tools/ask_user_tool.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Answered: {selected}",
                "Choose an option",
                "Your answer",
                "Or type your own answer",
            },
        )
        self.assertEqual(by_source["Answered: {selected}"].kind, "agent_tool_title")
        self.assertTrue(
            all(
                by_source[source].kind == "elicitation_field_title"
                for source in {"Choose an option", "Your answer", "Or type your own answer"}
            )
        )
        self.assertNotIn("The user declined to answer the question.", by_source)

    def test_extracts_fast_mode_confirmation_copy(self) -> None:
        source = "\n".join(
            [
                "fn fast_mode_confirmation(&self, _cx: &App) -> Option<FastModeConfirmation> {",
                "    Some(FastModeConfirmation {",
                '        title: "Enable Fast Mode for OpenAI?".into(),',
                '        message: "Fast mode sends requests using OpenAI priority.".into(),',
                "    })",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/language_models/src/provider/open_ai.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Enable Fast Mode for OpenAI?",
                "Fast mode sends requests using OpenAI priority.",
            },
        )
        self.assertEqual(
            by_source["Enable Fast Mode for OpenAI?"].call,
            "FastModeConfirmation.title",
        )
        self.assertEqual(
            by_source["Fast mode sends requests using OpenAI priority."].kind,
            "fast_mode_confirmation_message",
        )

    def test_extracts_update_title_tool_helper_strings(self) -> None:
        source = "\n".join(
            [
                "impl UpdateTitleTool {",
                "    pub(crate) fn title_for_input(input: Result<UpdateTitleToolInput, serde_json::Value>) -> SharedString {",
                "        let Ok(input) = input else {",
                '            return "Update title".into();',
                "        };",
                '        format!("Update title: {title}").into()',
                "    }",
                "}",
                "impl AgentTool for UpdateTitleTool {",
                "    fn run(self: Arc<Self>) -> Task<Result<Self::Output, Self::Output>> {",
                '        Ok("Session title updated".to_string())',
                "    }",
                "}",
                "fn normalize_title(title: &str) -> Result<String, String> {",
                '    let title = title.lines().next().unwrap_or("").trim();',
                "    if title.is_empty() {",
                '        return Err("Title cannot be empty".to_string());',
                "    }",
                "    Ok(title.to_string())",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent/src/tools/update_title_tool.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Update title",
                "Update title: {title}",
                "Session title updated",
                "Title cannot be empty",
            },
        )
        self.assertNotIn("", by_source)
        self.assertEqual(by_source["Update title"].call, "UpdateTitleTool.title_for_input")
        self.assertEqual(by_source["Session title updated"].kind, "agent_tool_output")
        self.assertEqual(by_source["Title cannot be empty"].kind, "agent_tool_error")

    def test_extracts_small_component_and_debugger_labels(self) -> None:
        source = "\n".join(
            [
                "fn render() {",
                '    ui::Chip::new("signed in");',
                '    Chip::new("Latest");',
                '    ToggleButtonSimple::new("Not Installed", selected, |_, _, _| {});',
                '    ViewWidth::new(1, "1 byte");',
                "}",
                'const ADAPTER_LOGS: &str = "Adapter Logs";',
                "impl std::fmt::Display for NewProcessMode {",
                "    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {",
                "        f.write_str(match self {",
                '            NewProcessMode::Debug => "Debug",',
                '            NewProcessMode::Attach => "Attach",',
                "        })",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/debugger_ui/src/new_process_modal.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "signed in",
                "Latest",
                "Not Installed",
                "1 byte",
                "Debug",
                "Attach",
            },
        )
        self.assertEqual(by_source["signed in"].kind, "chip")
        self.assertEqual(by_source["Not Installed"].call, "ToggleButtonSimple::new")
        self.assertEqual(by_source["1 byte"].kind, "debugger_memory_width")
        self.assertEqual(by_source["Debug"].call, "NewProcessMode.display")

    def test_extracts_visible_strings_from_local_bindings_used_by_ui_calls(self) -> None:
        source = "\n".join(
            [
                "fn render(query: Option<String>, is_archive: bool, cx: &mut App) {",
                "    let header = if query.is_some() {",
                '        "No matches for query"',
                "    } else {",
                '        "No outlines available"',
                "    };",
                "    Label::new(header);",
                "    let label = if is_archive {",
                '        "Hide Thread History"',
                "    } else {",
                '        "Show Thread History"',
                "    };",
                "    Tooltip::for_action(label, &ToggleThreadHistory, cx);",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/outline_panel/src/outline_panel.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "No matches for query",
                "No outlines available",
                "Hide Thread History",
                "Show Thread History",
            },
        )

    def test_local_binding_resolution_does_not_follow_the_current_let_initializer(self) -> None:
        source = "\n".join(
            [
                "fn render(title: SharedString) {",
                "    let title = SharedString::from(title);",
                "    Label::new(title.clone());",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/activity_indicator/src/activity_indicator.rs",
        )

        self.assertEqual(occurrences, [])

    def test_extracts_agent_notification_captions(self) -> None:
        source = "\n".join(
            [
                "fn handle_event(&mut self, used_tools: bool, window: &mut Window, cx: &mut Context<Self>) {",
                '    self.notify_for_action("Waiting for tool confirmation", window, cx);',
                '    self.notify_for_action("Waiting for input", window, cx);',
                "    self.notify_with_sound(",
                "        if used_tools {",
                '            "Finished running tools"',
                "        } else {",
                '            "New message"',
                "        },",
                "        IconName::ZedAssistant,",
                "        window,",
                "        cx,",
                "    );",
                '    self.notify_with_sound("Agent stopped due to an error", IconName::Warning, window, cx);',
                "}",
                '#[gpui::test] fn test_notification() { view.notify_for_action("Test caption", window, cx); }',
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/conversation_view.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Waiting for tool confirmation",
                "Waiting for input",
                "Finished running tools",
                "New message",
                "Agent stopped due to an error",
            },
        )
        self.assertEqual(by_source["Waiting for tool confirmation"].call, "notify_for_action")
        self.assertEqual(by_source["Agent stopped due to an error"].kind, "notification")

    def test_extracts_settings_migration_banner_messages(self) -> None:
        source = "\n".join(
            [
                "fn render(&mut self, err: String, cx: &mut Context<SettingsWindow>) {",
                "    this.child(banner(",
                '        "Failed to load your settings. Some values may be incorrect and changes may be lost.",',
                "        err,",
                "        &mut self.shown_errors,",
                "        cx,",
                "    ));",
                "    this.child(banner(",
                '        "Your settings are out of date, and need to be updated.",',
                "        match &self.current_file {",
                '            SettingsUiFile::User => "They can be automatically migrated to the latest version.",',
                '            SettingsUiFile::Project(_) => "They must be manually migrated to the latest version.",',
                "        }.to_string(),",
                "        &mut self.shown_errors,",
                "        cx,",
                "    ));",
                "    this.child(banner(",
                '        "Your settings file is out of date, automatic migration failed",',
                "        err.clone(),",
                "        &mut self.shown_errors,",
                "        cx,",
                "    ));",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_ui/src/settings_ui.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Failed to load your settings. Some values may be incorrect and changes may be lost.",
                "Your settings are out of date, and need to be updated.",
                "They can be automatically migrated to the latest version.",
                "They must be manually migrated to the latest version.",
                "Your settings file is out of date, automatic migration failed",
            },
        )
        self.assertEqual(
            by_source["Your settings are out of date, and need to be updated."].kind,
            "settings_warning_banner",
        )
        self.assertEqual(
            by_source["They must be manually migrated to the latest version."].kind,
            "settings_warning_detail",
        )

    def test_extracts_agent_retry_status_errors(self) -> None:
        source = "\n".join(
            [
                "fn retry() {",
                "    event_stream.send_retry(acp_thread::RetryStatus {",
                '        last_error: "Safety filter triggered".into(),',
                "        attempt: 1,",
                "        max_attempts: 1,",
                "        started_at: Instant::now(),",
                "        duration: Duration::MAX,",
                "        meta: None,",
                "    });",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent/src/thread.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Safety filter triggered"})
        self.assertEqual(by_source["Safety filter triggered"].call, "RetryStatus.last_error")
        self.assertEqual(by_source["Safety filter triggered"].kind, "retry_status_error")

    def test_extracts_thread_error_tuple_messages(self) -> None:
        source = "\n".join(
            [
                "fn thread_error(&self, cx: &mut Context<Self>) {",
                "    let message = format!(",
                '        "{} is not available with Zero Data Retention.",',
                "        self.current_model_name(cx)",
                "    );",
                '    ("data_retention_consent_required", None, message.into());',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/conversation_view/thread_view.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"{} is not available with Zero Data Retention."})
        self.assertEqual(
            by_source["{} is not available with Zero Data Retention."].call,
            "thread_error_message",
        )
        self.assertEqual(
            by_source["{} is not available with Zero Data Retention."].kind,
            "thread_error_message",
        )

    def test_extracts_toast_action_labels(self) -> None:
        source = "\n".join(
            [
                "fn toast_actions(workspace: &mut Workspace, cx: &mut Context<Self>) {",
                "    workspace.show_toast(",
                "        Toast::new(",
                "            NotificationId::unique::<ThreadSharedToast>(),",
                '            "Thread shared!",',
                "        )",
                "        .on_click(",
                '            "Copy URL",',
                "            move |_window, cx| {",
                "                cx.write_to_clipboard(ClipboardItem::new_string(share_url.clone()));",
                "            },",
                "        ),",
                "        cx,",
                "    );",
                "    workspace.show_toast(",
                "        Toast::new(",
                "            NotificationId::unique::<CopilotErrorToast>(),",
                '            format!("Copilot can\'t be started: {}", e),',
                "        )",
                "        .on_click(",
                '            "Reinstall Copilot",',
                "            move |window, cx| reinstall(window, cx),",
                "        ),",
                "        cx,",
                "    );",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/conversation_view/thread_view.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Thread shared!",
                "Copy URL",
                "Copilot can't be started: {}",
                "Reinstall Copilot",
            },
        )
        self.assertEqual(by_source["Copy URL"].call, "Toast::on_click")
        self.assertEqual(by_source["Copy URL"].kind, "toast_action")
        self.assertEqual(by_source["Reinstall Copilot"].call, "Toast::on_click")
        self.assertEqual(by_source["Reinstall Copilot"].kind, "toast_action")

    def test_extracts_bundled_file_titles_only(self) -> None:
        source = "\n".join(
            [
                "fn register(cx: &mut App) {",
                "    open_bundled_file(",
                "        workspace,",
                '        asset_str::<Assets>("licenses.md"),',
                '        "Open Source License Attribution",',
                '        "Markdown",',
                "        window,",
                "        cx,",
                "    );",
                '    open_bundled_file(workspace, settings::default_settings(), "Default Settings", "JSON", window, cx);',
                '    open_bundled_file(workspace, settings::default_keymap(), "Default Key Bindings", "JSON", window, cx);',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/zed/src/zed.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Open Source License Attribution",
                "Default Settings",
                "Default Key Bindings",
            },
        )

    def test_extracts_completion_kind_tooltip_names(self) -> None:
        source = "\n".join(
            [
                "fn render(kind: CompletionItemKind) {",
                "    badge.tooltip(Tooltip::text(completion_kind_name(kind)));",
                "}",
                "fn completion_kind_name(kind: CompletionItemKind) -> &'static str {",
                "    match kind {",
                '        CompletionItemKind::TEXT => "Text",',
                '        CompletionItemKind::METHOD => "Method",',
                '        CompletionItemKind::TYPE_PARAMETER => "Type Parameter",',
                '        _ => "Unknown",',
                "    }",
                "}",
                "fn completion_kind_letter(kind: CompletionItemKind) -> Option<&'static str> {",
                "    Some(match kind {",
                '        CompletionItemKind::TEXT => "t",',
                '        CompletionItemKind::METHOD => "m",',
                '        _ => "?",',
                "    })",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/editor/src/code_context_menus.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Text", "Method", "Type Parameter", "Unknown"},
        )

    def test_extracts_prompt_error_titles_and_details(self) -> None:
        source = "\n".join(
            [
                "fn show_errors(workspace: &mut Workspace, task: Task<anyhow::Result<()>>) {",
                '    workspace.show_error(&"There’s no active call; join one first.", cx);',
                '    task.detach_and_prompt_err("Failed to move channel", window, cx, |e, _, _| {',
                "        match e.error_code() {",
                '            ErrorCode::BadPublicNesting => Some("Public channels must have public parents".into()),',
                '            ErrorCode::CircularNesting => Some("You cannot move a channel into itself".into()),',
                "            _ => None,",
                "        }",
                "    });",
                '    task.detach_and_prompt_err("Sharing Screen Failed", window, cx, |e, _, _| Some(format!("{e:?}")));',
                '    task.prompt_err("Failed to connect", window, cx, |_, _, _| None);',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/collab_ui/src/collab_panel.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "There’s no active call; join one first.",
                "Failed to move channel",
                "Public channels must have public parents",
                "You cannot move a channel into itself",
                "Sharing Screen Failed",
                "Failed to connect",
            },
        )
        self.assertEqual(by_source["Failed to move channel"].kind, "error_prompt")
        self.assertEqual(by_source["Public channels must have public parents"].kind, "error_detail")
        self.assertEqual(by_source["There’s no active call; join one first."].call, "show_error")
        self.assertNotIn("{e:?}", by_source)

    def test_extracts_git_panel_error_spawn_prompts(self) -> None:
        occurrences = extract_ui_strings_from_source(
            'error_spawn("There are still conflicts. You must stage these before committing", window, cx);',
            relative_path="crates/git_ui/src/git_panel.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"There are still conflicts. You must stage these before committing"},
        )
        self.assertEqual(occurrences[0].call, "error_spawn")

    def test_extracts_project_panel_prompt_answers_from_maybe_macro(self) -> None:
        source = "\n".join(
            [
                "fn restore_file(window: &mut Window, cx: &mut Context<Self>) {",
                "    maybe!({",
                '        Some(window.prompt(PromptLevel::Info, &prompt, None, &["Restore", "Cancel"], cx));',
                "        let operation = if trash { \"Trash\" } else { \"Delete\" };",
                "        Some(window.prompt(",
                "            PromptLevel::Info,",
                "            &prompt,",
                "            detail,",
                '            &[operation, "Cancel"],',
                "            cx,",
                "        ));",
                "    });",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/project_panel/src/project_panel.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Restore", "Cancel", "Trash", "Delete"})
        self.assertEqual(by_source["Restore"].call, "project_panel_prompt_answer")
        self.assertEqual(by_source["Restore"].kind, "prompt_answer")
        self.assertEqual(by_source["Trash"].call, "project_panel_prompt_answer")
        self.assertEqual(by_source["Delete"].call, "project_panel_prompt_answer")

    def test_extracts_git_commit_view_stash_prompt_actions(self) -> None:
        source = "\n".join(
            [
                "fn apply_stash(workspace: &mut Workspace, window: &mut Window, cx: &mut App) {",
                "    Self::stash_action(",
                "        workspace,",
                '        "Apply",',
                "        window,",
                "        cx,",
                "        async move |repository, sha, stash, commit_view, workspace, cx| {},",
                "    );",
                "    Self::stash_action(workspace, \"Pop\", window, cx, callback);",
                "    Self::stash_action(workspace, \"Drop\", window, cx, callback);",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui/src/commit_view.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Apply", "Pop", "Drop"})
        self.assertEqual(by_source["Apply"].call, "stash_action")
        self.assertEqual(by_source["Apply"].kind, "prompt_answer")

    def test_extracts_language_model_configuration_error_prompts(self) -> None:
        source = "\n".join(
            [
                "#[derive(Error)]",
                "pub enum ConfigurationError {",
                '    #[error("Configure at least one LLM provider to start using the panel.")]',
                "    NoProvider,",
                '    #[error("LLM provider is not configured or does not support the configured model.")]',
                "    ModelNotFound,",
                '    #[error("{} LLM provider is not configured.", .0.name().0)]',
                "    ProviderNotAuthenticated(Arc<dyn LanguageModelProvider>),",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/language_model/src/registry.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Configure at least one LLM provider to start using the panel.",
                "LLM provider is not configured or does not support the configured model.",
                "{} LLM provider is not configured.",
            },
        )
        self.assertEqual(
            by_source[
                "LLM provider is not configured or does not support the configured model."
            ].call,
            "ConfigurationError",
        )
        self.assertEqual(
            by_source[
                "LLM provider is not configured or does not support the configured model."
            ].kind,
            "configuration_error",
        )

    def test_extracts_language_model_provider_configured_card_labels(self) -> None:
        source = "\n".join(
            [
                "fn render(cx: &mut Context<Self>) {",
                "    let configured_card_label = if env_var_set {",
                '        format!("API key set in {API_KEY_ENV_VAR_NAME} environment variable")',
                "    } else {",
                '        "API key configured".to_string()',
                "    };",
                '    let other_label = format!("API key configured for {}", api_url);',
                '    ConfiguredApiCard::new("openai-reset-key", configured_card_label);',
                '    ConfiguredApiCard::new("copilot-authorized", "Authorized");',
                "    let label = state",
                "        .email()",
                '        .map(|e| format!("Signed in as {e}"))',
                '        .unwrap_or_else(|| "Signed in".to_string());',
                '    ConfiguredApiCard::new("openai-subscribed-sign-out", SharedString::from(label));',
                '    let super_grok = state.email().map(|email| format!("Signed in as {email}"));',
                '    let auth = "Using IAM credentials".into();',
                '    let auth = format!("Using Bedrock API Key from {} environment variable", key);',
                '    section_header("Static Credentials".into());',
                '    section_header("Using the API key".into());',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/language_models/src/provider/open_ai.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "API key set in {API_KEY_ENV_VAR_NAME} environment variable",
                "API key configured",
                "API key configured for {}",
                "Authorized",
                "Signed in as {e}",
                "Signed in as {email}",
                "Signed in",
                "Using IAM credentials",
                "Using Bedrock API Key from {} environment variable",
                "Static Credentials",
                "Using the API key",
            },
        )
        self.assertEqual(by_source["API key configured"].call, "ConfiguredApiCard::new")
        self.assertEqual(by_source["API key configured"].kind, "configured_api_card_label")
        self.assertEqual(by_source["Authorized"].kind, "configured_api_card_label")
        self.assertEqual(by_source["Signed in"].call, "ConfiguredApiCard::new")
        self.assertEqual(by_source["Static Credentials"].call, "section_header")
        self.assertNotIn("openai-reset-key", by_source)

    def test_extracts_language_model_provider_inline_descriptions(self) -> None:
        source = "\n".join(
            [
                'const SUBSCRIPTION_DESCRIPTION: &str = "Sign in with your ChatGPT Plus or Pro subscription to use OpenAI models in Zed\'s agent.";',
                "fn inline_description(&self, _cx: &App) -> Option<InlineDescription> {",
                "    Some(InlineDescription::Text(",
                '        "To use OpenCode models in Zed, you need an API key.".into(),',
                "    ))",
                "}",
                "fn other_inline_description(&self, _cx: &App) -> Option<language_model::InlineDescription> {",
                "    Some(language_model::InlineDescription::Text(",
                '        "Requires an active GitHub Copilot subscription.".into(),',
                "    ))",
                "}",
                "fn inline_title(&self, cx: &App) -> Option<SharedString> {",
                '    Some("Configure ChatGPT".into())',
                "}",
                "const SUPER_GROK_DESCRIPTION: &str =",
                '    "Sign in with your SuperGrok subscription to use Grok models in Zed\'s agent.";',
                "fn super_grok_title(&self) -> Option<SharedString> {",
                '    Some("Configure SuperGrok".into())',
                "}",
                "fn zed_ai_description() -> &'static str {",
                '    "You have access to Zed\'s hosted models through your Pro subscription."',
                "}",
                "fn trial_description() -> &'static str {",
                '    "Your Pro trial includes $5 of GPT Luna and unlimited edit predictions for 14 days from trial start."',
                "}",
                "fn trial_offer_description() -> &'static str {",
                '    "Start a free trial with $5 of GPT Luna and unlimited edit predictions for 14 days from trial start."',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/language_models/src/provider/opencode.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Sign in with your ChatGPT Plus or Pro subscription to use OpenAI models in Zed's agent.",
                "To use OpenCode models in Zed, you need an API key.",
                "Requires an active GitHub Copilot subscription.",
                "Configure ChatGPT",
                "Sign in with your SuperGrok subscription to use Grok models in Zed's agent.",
                "Configure SuperGrok",
                "You have access to Zed's hosted models through your Pro subscription.",
                "Your Pro trial includes $5 of GPT Luna and unlimited edit predictions for 14 days from trial start.",
                "Start a free trial with $5 of GPT Luna and unlimited edit predictions for 14 days from trial start.",
            },
        )
        self.assertEqual(
            by_source["To use OpenCode models in Zed, you need an API key."].kind,
            "inline_description",
        )
        self.assertEqual(by_source["Configure ChatGPT"].kind, "inline_title")
        self.assertEqual(by_source["Configure SuperGrok"].kind, "inline_title")

    def test_extracts_super_grok_inference_forbidden_message(self) -> None:
        source = "\n".join(
            [
                'const CALLBACK_PATH: &str = "/callback";',
                'const INFERENCE_FORBIDDEN_MESSAGE: &str = "Login succeeded, but this Grok account cannot use the API \\',
                "    (HTTP 403). Some plans do not include this access. You can also use the separate xAI provider \\",
                '    with an API key from console.x.ai.";',
            ]
        )
        message = (
            "Login succeeded, but this Grok account cannot use the API (HTTP 403). Some plans "
            "do not include this access. You can also use the separate xAI provider with an "
            "API key from console.x.ai."
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/x_ai_subscribed/src/x_ai_subscribed.rs",
        )
        other_crate = extract_ui_strings_from_source(
            source,
            relative_path="crates/x_ai/src/x_ai.rs",
        )

        self.assertEqual(
            [(occurrence.source, occurrence.kind, occurrence.call) for occurrence in occurrences],
            [(message, "provider_model_error", "SuperGrok.inference_forbidden")],
        )
        self.assertEqual(other_crate, [])

    def test_extracts_agent_tool_call_icon_tooltips(self) -> None:
        source = "\n".join(
            [
                "fn render_interrupted(cx: &mut App) -> impl IntoElement {",
                '    div().tooltip(Tooltip::text("Interrupted Edit"))',
                "}",
                "fn tool_call_icon_tooltip(",
                "    tool_name: Option<&SharedString>,",
                "    interrupted_edit: bool,",
                ") -> Option<SharedString> {",
                "    match (tool_name, interrupted_edit) {",
                '        (Some(name), true) => Some(format!("Interrupted Edit\\nTool: {name}").into()),',
                '        (Some(name), false) => Some(format!("Tool: {name}").into()),',
                '        (None, true) => Some("Interrupted Edit".into()),',
                "        (None, false) => None,",
                "    }",
                "}",
                'fn other_id() -> Option<SharedString> { Some("tool-call-icon".into()) }',
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/conversation_view/thread_view.rs",
        )

        self.assertEqual(
            sorted(
                (occurrence.source, occurrence.line, occurrence.kind, occurrence.call)
                for occurrence in occurrences
            ),
            [
                ("Interrupted Edit", 2, "tooltip", "Tooltip::text"),
                ("Interrupted Edit", 11, "tooltip", "tool_call_icon_tooltip"),
                ("Interrupted Edit\nTool: {name}", 9, "tooltip", "tool_call_icon_tooltip"),
                ("Tool: {name}", 10, "tooltip", "tool_call_icon_tooltip"),
            ],
        )

    def test_extracts_subscription_provider_auth_errors(self) -> None:
        source = "\n".join(
            [
                "state.last_auth_error =",
                '    Some("Failed to save credentials. Please try again.".into());',
                'state.last_auth_error = Some("Sign-in failed. Please try again.".into());',
                "s.last_auth_error = Some(",
                '    "Your SuperGrok session has expired. Sign in again.".into(),',
                ");",
                'let provider = "SuperGrok".into();',
            ]
        )

        for relative_path in (
            "crates/openai_subscribed/src/openai_subscribed.rs",
            "crates/x_ai_subscribed/src/x_ai_subscribed.rs",
        ):
            occurrences = extract_ui_strings_from_source(source, relative_path=relative_path)
            self.assertEqual(
                [
                    (occurrence.source, occurrence.line, occurrence.kind, occurrence.call)
                    for occurrence in occurrences
                ],
                [
                    (
                        "Failed to save credentials. Please try again.",
                        2,
                        "provider_credential_error",
                        "SubscriptionState.last_auth_error",
                    ),
                    (
                        "Sign-in failed. Please try again.",
                        3,
                        "provider_credential_error",
                        "SubscriptionState.last_auth_error",
                    ),
                    (
                        "Your SuperGrok session has expired. Sign in again.",
                        5,
                        "provider_credential_error",
                        "SubscriptionState.last_auth_error",
                    ),
                ],
            )
        self.assertEqual(
            extract_ui_strings_from_source(source, relative_path="crates/x_ai/src/x_ai.rs"),
            [],
        )

    def test_extracts_acp_thread_fallback_messages_but_not_test_assertions(self) -> None:
        source = "\n".join(
            [
                "let title = tool_name",
                '    .unwrap_or_else(|| "Tool call".into());',
                "markdown: Self::create_markdown(",
                '    "Image content could not be displayed.".into(),',
                ");",
                "let description = if is_audio {",
                '    "Audio content is not supported."',
                "} else {",
                '    "This content is not supported."',
                "};",
                'label: cx.new(|cx| Markdown::new("Tool call not found".into(), None, None, cx)),',
                'title: Some("Tool call not found".into()),',
                "mod tests {",
                '    assert!(text.contains("Audio content is not supported."));',
                '    assert!(markdown_text.contains("Tool call not found"));',
                '    (acp::ToolCall::new("tool", ""), "Tool call", false),',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/acp_thread/src/acp_thread.rs",
        )

        self.assertEqual(
            sorted(
                (occurrence.source, occurrence.line, occurrence.kind, occurrence.call)
                for occurrence in occurrences
            ),
            [
                ("Audio content is not supported.", 7, "thread_error_message", "ContentBlock.unsupported"),
                ("Image content could not be displayed.", 4, "thread_error_message", "ContentBlock.unsupported"),
                ("This content is not supported.", 9, "thread_error_message", "ContentBlock.unsupported"),
                ("Tool call", 2, "agent_tool_title", "ToolCall.label_text"),
                ("Tool call not found", 11, "agent_tool_title", "AcpThread.missing_tool_call"),
                ("Tool call not found", 12, "agent_tool_title", "AcpThread.missing_tool_call"),
            ],
        )

    def test_extracts_language_suggestion_notification_fields(self) -> None:
        source = "\n".join(
            [
                "const SUGGESTIONS_BY_LANGUAGE: &[LanguageAdditionSuggestion] = &[LanguageAdditionSuggestion {",
                '    extension_id: "emmet",',
                '    languages: &["HTML", "Vue.js"],',
                '    title: "Emmet is available for this file",',
                '    description: "Emmet expands abbreviations such as `ul>li*3` into HTML and `m10` into CSS.",',
                '    docs_url: "https://zed.dev/docs/languages/emmet",',
                '    install_message: "Install Emmet",',
                "}];",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/extension_suggest/src/extension_suggest.rs",
        )

        self.assertEqual(
            sorted((occurrence.source, occurrence.kind, occurrence.call) for occurrence in occurrences),
            [
                (
                    "Emmet expands abbreviations such as `ul>li*3` into HTML and `m10` into CSS.",
                    "notification",
                    "LanguageAdditionSuggestion.description",
                ),
                ("Emmet is available for this file", "notification_title", "LanguageAdditionSuggestion.title"),
                ("Install Emmet", "notification_message", "LanguageAdditionSuggestion.install_message"),
            ],
        )

    def test_extracts_cloud_provider_inline_subscription_titles(self) -> None:
        source = "\n".join(
            [
                "let title = match user_store.plan() {",
                '    Some(Plan::ZedPro) => Some("Subscribed to Pro".into()),',
                '    Some(Plan::ZedProTrial) => Some("Subscribed to Pro Trial".into()),',
                '    Some(Plan::ZedStudent) => Some("Subscribed to Student".into()),',
                '    Some(Plan::ZedBusiness) => Some("Subscribed to Business".into()),',
                '    Some(Plan::ZedVip) => Some("Subscribed to VIP".into()),',
                "    Some(Plan::ZedFree) | None => None,",
                "};",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/language_models/src/provider/cloud.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Subscribed to Pro",
                "Subscribed to Pro Trial",
                "Subscribed to Student",
                "Subscribed to Business",
                "Subscribed to VIP",
            },
        )
        for occurrence in by_source.values():
            self.assertEqual(occurrence.call, "InlineProviderSettings.title")
            self.assertEqual(occurrence.kind, "label")

    def test_extracts_sandbox_status_tooltip_sections_and_rows(self) -> None:
        source = "\n".join(
            [
                "fn render_tooltip(policy: &SandboxPolicyDisplay) {",
                '    let mut section = SandboxSection::new("Defined in your settings:");',
                '    section = section.group(SandboxGroup::new("Write Access").rows(sandbox_fs_rows(&policy.fs)));',
                '    section = section.group(SandboxGroup::new("Network Access").rows(sandbox_network_rows(&policy.network)));',
                '    SandboxSection::new("Allowed for this thread:");',
                '    SandboxRow::message("All paths except protected Git metadata");',
                '    SandboxRow::message("All domains (unrestricted)");',
                '    SandboxRow::message("None");',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/conversation_view/thread_view.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Defined in your settings:",
                "Write Access",
                "Network Access",
                "Allowed for this thread:",
                "All paths except protected Git metadata",
                "All domains (unrestricted)",
                "None",
            },
        )
        self.assertEqual(
            by_source["Defined in your settings:"].kind,
            "sandbox_status_section",
        )
        self.assertEqual(by_source["Write Access"].kind, "sandbox_status_group")
        self.assertEqual(
            by_source["All paths except protected Git metadata"].kind,
            "sandbox_status_message",
        )

    def test_extracts_agent_elicitation_validation_messages(self) -> None:
        source = "\n".join(
            [
                "fn collect(title: SharedString) {",
                '    Err(format!("{} is required", title).into());',
                '    Err(format!("{} needs more selections", title).into());',
                '    Err(format!("{} has too many selections", title).into());',
                '    Err(format!("{title} must be a number").into());',
                '    Err(format!("{title} must be a finite number").into());',
                '    Err(format!("{title} must be at least {minimum}").into());',
                '    Err(format!("{title} must be at most {maximum}").into());',
                '    Err(format!("{title} must be an integer").into());',
                '    Err(format!("{title} is too short").into());',
                '    Err(format!("{title} is too long").into());',
                '    Err(format!("{title} must be one of the provided options").into());',
                '    Err(format!("{title} has an invalid validation pattern").into());',
                '    Err(format!("{title} has an invalid validation format").into());',
                '    Err(format!("{title} does not match the requested constraints").into());',
                '    Err(format!("{title} does not match the requested pattern").into());',
                '    Err(format!("{title} must be {format}").into());',
                "}",
                "fn string_format_label(format: acp::StringFormat) -> Option<&'static str> {",
                '    Some("an email address");',
                '    Some("a URI");',
                '    Some("a date");',
                '    Some("a date and time");',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/conversation_view/elicitation.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "{} is required",
                "{} needs more selections",
                "{} has too many selections",
                "{title} must be a number",
                "{title} must be a finite number",
                "{title} must be at least {minimum}",
                "{title} must be at most {maximum}",
                "{title} must be an integer",
                "{title} is too short",
                "{title} is too long",
                "{title} must be one of the provided options",
                "{title} has an invalid validation pattern",
                "{title} has an invalid validation format",
                "{title} does not match the requested constraints",
                "{title} does not match the requested pattern",
                "{title} must be {format}",
                "an email address",
                "a URI",
                "a date",
                "a date and time",
            },
        )
        self.assertEqual(by_source["{} is required"].kind, "elicitation_validation_error")
        self.assertEqual(by_source["a URI"].kind, "elicitation_format_label")

    def test_extracts_debugger_breakpoint_control_strip_tooltip_labels(self) -> None:
        source = "\n".join(
            [
                "fn render_control_strip(&self) {",
                "    let remove_breakpoint_tooltip = selection_kind.map(|(kind, _)| match kind {",
                '        SelectedBreakpointKind::Source => "Remove breakpoint from a breakpoint list",',
                "        SelectedBreakpointKind::Exception => {",
                '            "Exception Breakpoints cannot be removed from the breakpoint list"',
                "        }",
                '        SelectedBreakpointKind::Data => "Remove data breakpoint from a breakpoint list",',
                "    });",
                "    let toggle_label = selection_kind.map(|(_, is_enabled)| {",
                "        if is_enabled {",
                "            (",
                '                "Disable Breakpoint",',
                '                "Disable a breakpoint without removing it from the list",',
                "            )",
                "        } else {",
                '            ("Enable Breakpoint", "Re-enable a breakpoint")',
                "        }",
                "    });",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/debugger_ui/src/session/running/breakpoint_list.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Remove breakpoint from a breakpoint list",
                "Exception Breakpoints cannot be removed from the breakpoint list",
                "Remove data breakpoint from a breakpoint list",
                "Disable Breakpoint",
                "Disable a breakpoint without removing it from the list",
                "Enable Breakpoint",
                "Re-enable a breakpoint",
            },
        )
        self.assertEqual(by_source["Disable Breakpoint"].call, "breakpoint_control_tooltip")
        self.assertEqual(
            by_source["Disable a breakpoint without removing it from the list"].kind,
            "tooltip_meta",
        )

    def test_extracts_lsp_and_sidebar_tuple_menu_labels(self) -> None:
        lsp_source = "\n".join(
            [
                "fn render() {",
                "    for (option, label) in [",
                '        (TraceValue::Off, "Off"),',
                '        (TraceValue::Messages, "Messages"),',
                '        (TraceValue::Verbose, "Verbose"),',
                "    ] {",
                "        menu = menu.entry(label, None, handler);",
                "    }",
                "    for (option, label) in [",
                '        (MessageType::LOG, "Log"),',
                '        (MessageType::INFO, "Info"),',
                '        (MessageType::WARNING, "Warning"),',
                '        (MessageType::ERROR, "Error"),',
                "    ] {",
                "        menu = menu.entry(label, None, handler);",
                "    }",
                "}",
            ]
        )

        lsp_occurrences = extract_ui_strings_from_source(
            lsp_source,
            relative_path="crates/language_tools/src/lsp_log_view.rs",
        )
        self.assertEqual(
            {occurrence.source for occurrence in lsp_occurrences},
            {"Off", "Messages", "Verbose", "Log", "Info", "Warning", "Error"},
        )

        sidebar_source = "\n".join(
            [
                "fn sidebar_side_context_menu(cx: &App) {",
                "    let positions: [(SidebarDockPosition, &str); 2] = [",
                '        (SidebarDockPosition::Left, "Left"),',
                '        (SidebarDockPosition::Right, "Right"),',
                "    ];",
                "    for (position, label) in positions {",
                "        menu = menu.toggleable_entry(label, selected, IconPosition::Start, None, handler);",
                "    }",
                "}",
            ]
        )

        sidebar_occurrences = extract_ui_strings_from_source(
            sidebar_source,
            relative_path="crates/workspace/src/multi_workspace.rs",
        )
        by_source = {occurrence.source: occurrence for occurrence in sidebar_occurrences}
        self.assertEqual(set(by_source), {"Left", "Right"})
        self.assertEqual(by_source["Left"].call, "sidebar_side_context_menu")
        self.assertEqual(by_source["Left"].kind, "context_menu_entry")

    def test_extracts_changed_ui_fallbacks_and_separator_labels(self) -> None:
        cases = [
            (
                "\n".join(
                    [
                        "fn render(&mut self) {",
                        '    let primary_action = self.primary_action.unwrap_or_else(|| "Ok".into());',
                        '    let dismiss_label = self.dismiss_label.unwrap_or_else(|| "Cancel".into());',
                        "}",
                    ]
                ),
                "crates/ui/src/components/notification/alert_modal.rs",
                {"Ok", "Cancel"},
                "AlertModal::default_footer",
            ),
            (
                "\n".join(
                    [
                        "fn render_kernel_status(&self) {",
                        "    let kernel_name = self.kernel_specification",
                        "        .as_ref()",
                        "        .map(|spec| spec.name().to_string())",
                        '        .unwrap_or_else(|| "Select Kernel".to_string());',
                        "}",
                    ]
                ),
                "crates/repl/src/notebook/notebook_ui.rs",
                {"Select Kernel"},
                "kernel_name_fallback",
            ),
            (
                "\n".join(
                    [
                        "fn entries(&self) {",
                        '    entries.push(LanguageModelPickerEntry::Separator("Favorite".into()));',
                        '    entries.push(LanguageModelPickerEntry::Separator("Recommended".into()));',
                        '    entries.push(ModelPickerEntry::Separator("All".into()));',
                        "}",
                    ]
                ),
                "crates/language_model_selector/src/language_model_selector.rs",
                {"Favorite", "Recommended", "All"},
                "model_selector_separator",
            ),
            (
                "\n".join(
                    [
                        "fn render(&self, settings: AgentSettings) {",
                        "    let profile_name = settings.profiles",
                        "        .get(&mode.profile_id)",
                        "        .map(|profile| profile.name.clone())",
                        '        .unwrap_or_else(|| "Unknown".into());',
                        "}",
                    ]
                ),
                "crates/agent_ui/src/agent_configuration/manage_profiles_modal.rs",
                {"Unknown"},
                "profile_name_fallback",
            ),
            (
                "\n".join(
                    [
                        "fn suggest_commit_message(&self) {",
                        "    let action_text = if git_status_entry.status.is_deleted() {",
                        '        Some("Delete")',
                        "    } else if git_status_entry.status.is_created() {",
                        '        Some("Create")',
                        "    } else if git_status_entry.status.is_modified() {",
                        '        Some("Update")',
                        "    } else {",
                        "        None",
                        "    };",
                        "}",
                    ]
                ),
                "crates/git_ui/src/git_panel.rs",
                {"Delete", "Create", "Update"},
                "suggest_commit_message_action",
            ),
            (
                "\n".join(
                    [
                        "fn render_insert_context_menu(&self) {",
                        '    this.submenu_with_colored_icon("Skills", IconName::Sparkle, Color::Muted, menu);',
                        '    let tooltip_label = format!("Stop Following the {}", self.agent_id);',
                        '    let tooltip_label = format!("Stop Following {}", self.agent_id);',
                        '    let tooltip_label = format!("Follow the {}", self.agent_id);',
                        '    let tooltip_label = format!("Follow {}", self.agent_id);',
                        "}",
                    ]
                ),
                "crates/agent_ui/src/conversation_view/thread_view.rs",
                {
                    "Skills",
                    "Stop Following the {}",
                    "Stop Following {}",
                    "Follow the {}",
                    "Follow {}",
                },
                None,
            ),
            (
                "\n".join(
                    [
                        "fn render_mermaid_tabs() {",
                        '    render_mermaid_tab_button("Preview", source_offset, true, handler);',
                        '    render_mermaid_tab_button("Code", source_offset, false, handler);',
                        "}",
                    ]
                ),
                "crates/markdown/src/mermaid.rs",
                {"Preview", "Code"},
                "render_mermaid_tab_button",
            ),
            (
                "\n".join(
                    [
                        "async fn move_to_applications() {",
                        '    PromptButton::ok("Yes"),',
                        '    PromptButton::cancel("No"),',
                        "    PromptButton::new(\"Don't ask me again\"),",
                        "}",
                    ]
                ),
                "crates/zed/src/zed/move_to_applications.rs",
                {"Yes", "No", "Don't ask me again"},
                "move_to_applications_prompt_answer",
            ),
            (
                'fn main() { Notification::new("Zed failed to launch"); }',
                "crates/zed/src/main.rs",
                {"Zed failed to launch"},
                "Notification::new",
            ),
            (
                "\n".join(
                    [
                        "fn show_no_thread_summary_model_toast(workspace: Entity<Workspace>, cx: &mut App) {",
                        "    Self::show_thread_title_toast(",
                        "        workspace,",
                        '        "No model is configured for summarizing thread titles.",',
                        "        cx,",
                        "    );",
                        "}",
                    ]
                ),
                "crates/sidebar/src/sidebar.rs",
                {"No model is configured for summarizing thread titles."},
                "show_thread_title_toast",
            ),
            (
                "\n".join(
                    [
                        "fn build_permission_options(&self) {",
                        '    format!("Always for {}", tool_name.replace(\'_\', " "));',
                        '    format!("Always for `{}` commands", display);',
                        '    format!("Always for `{}`", display);',
                        '    format!("Always for {display_name} MCP tool");',
                        '    "Only this time".to_string();',
                        "}",
                    ]
                ),
                "crates/agent/src/thread.rs",
                {
                    "Always for `{}` commands",
                    "Always for `{}`",
                    "Only this time",
                },
                None,
            ),
            (
                "\n".join(
                    [
                        "fn render_lsp_menu_item(&self) {",
                        '    BinaryStatus::Starting => Some((Color::Modified, "Starting…")),',
                        '    BinaryStatus::Stopped => Some((Color::Disabled, "Stopped")),',
                        '    BinaryStatus::Failed { .. } => Some((Color::Error, "Error")),',
                        '    ServerHealth::Ok => (Color::Success, "Running"),',
                        '    ServerHealth::Warning => (Color::Warning, "Warning"),',
                        '    ServerHealth::Error => (Color::Error, "Error"),',
                        "}",
                    ]
                ),
                "crates/language_tools/src/lsp_button.rs",
                {"Starting…", "Stopped", "Error", "Running", "Warning"},
                "lsp_status_label",
            ),
        ]

        for source, relative_path, expected_sources, expected_call in cases:
            with self.subTest(relative_path=relative_path):
                occurrences = extract_ui_strings_from_source(
                    source,
                    relative_path=relative_path,
                )

                by_source = {occurrence.source: occurrence for occurrence in occurrences}
                self.assertEqual(set(by_source), expected_sources)
                if expected_call is not None:
                    for expected_source in expected_sources:
                        self.assertEqual(by_source[expected_source].call, expected_call)

    def test_extracts_add_llm_provider_input_labels_and_textual_placeholders(self) -> None:
        source = "\n".join(
            [
                "fn render(provider: LlmCompatibleProvider, window: &mut Window, cx: &mut App) {",
                '    single_line_input("Provider Name", provider.name(), None, 1, window, cx);',
                '    single_line_input("API URL", provider.api_url(), None, 2, window, cx);',
                '    single_line_input("Model Name", "e.g. gpt-5, claude-opus-4", None, 4, window, cx);',
                '    single_line_input("Max Completion Tokens", "200000", Some("200000"), 5, window, cx);',
                '    single_line_input("Max Output Tokens", "Max Output Tokens", Some("32000"), 6, window, cx);',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/agent_configuration/add_llm_provider_modal.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Provider Name",
                "API URL",
                "Model Name",
                "e.g. gpt-5, claude-opus-4",
                "Max Completion Tokens",
                "Max Output Tokens",
            },
        )
        self.assertEqual(by_source["Provider Name"].kind, "input_label")
        self.assertEqual(by_source["e.g. gpt-5, claude-opus-4"].kind, "placeholder")
        self.assertNotIn("200000", by_source)
        self.assertNotIn("32000", by_source)

    def test_extracts_llm_provider_descriptions_credentials_and_placeholders(self) -> None:
        modal_source = "\n".join(
            [
                "impl LlmCompatibleProvider {",
                "    fn description(&self) -> &'static str {",
                "        match self {",
                '            Self::OpenAi => "This provider will use an OpenAI compatible API.",',
                '            Self::Anthropic => "This provider will use an Anthropic Messages compatible API.",',
                "        }",
                "    }",
                "}",
            ]
        )
        provider_source = "\n".join(
            [
                "fn configuration_view_v2(&self, window: &mut Window, cx: &mut App) {",
                "    crate::ApiKeyEditor::new(",
                "        state,",
                '        "https://console.mistral.ai/api-keys",',
                '        "Paste your Mistral API key",',
                "        status,",
                "        set,",
                "        reset,",
                "        window,",
                "        cx,",
                "    );",
                "}",
                "fn authentication_error_message(&self) -> SharedString {",
                '    "Your ChatGPT subscription session is invalid or has expired. Sign in again via the Agent Panel settings to continue.".into()',
                "}",
                "fn missing_credentials_error_message(&self) -> SharedString {",
                '    "You are not signed in to your ChatGPT account. Sign in via the Agent Panel settings to continue.".into()',
                "}",
                "fn show_disabled_model(error: anyhow::Error) {",
                '    Model::new_disabled(name, format!("Failed to fetch model from API: {error}"));',
                "}",
            ]
        )

        modal_occurrences = extract_ui_strings_from_source(
            modal_source,
            relative_path="crates/agent_ui/src/agent_configuration/add_llm_provider_modal.rs",
        )
        provider_occurrences = extract_ui_strings_from_source(
            provider_source,
            relative_path="crates/language_models/src/provider/mistral.rs",
        )

        by_source = {
            occurrence.source: occurrence
            for occurrence in [*modal_occurrences, *provider_occurrences]
        }
        self.assertTrue(
            {
                "This provider will use an OpenAI compatible API.",
                "This provider will use an Anthropic Messages compatible API.",
                "Paste your Mistral API key",
                "Your ChatGPT subscription session is invalid or has expired. Sign in again via the Agent Panel settings to continue.",
                "You are not signed in to your ChatGPT account. Sign in via the Agent Panel settings to continue.",
                "Failed to fetch model from API: {error}",
            }.issubset(by_source)
        )
        self.assertEqual(by_source["Paste your Mistral API key"].kind, "placeholder")
        self.assertEqual(
            by_source["This provider will use an Anthropic Messages compatible API."].kind,
            "llm_provider_description",
        )

    def test_extracts_add_llm_provider_user_facing_errors(self) -> None:
        source = "\n".join(
            [
                "fn save_provider_to_settings(input: &AddLlmProviderInput) -> Task<Result<(), SharedString>> {",
                '    return Task::ready(Err("Provider Name cannot be empty".into()));',
                '    return Task::ready(Err("Provider Name is already taken by another provider".into()));',
                '    return Task::ready(Err("API URL cannot be empty".into()));',
                '    return Task::ready(Err("API Key cannot be empty".into()));',
                '    return Task::ready(Err("Model Names must be unique".into()));',
                "}",
                "fn render(&mut self) {",
                "    if let Some(error) = self.last_error.clone() {",
                "        Banner::new().severity(Severity::Warning).child(div().text_xs().child(error));",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/agent_configuration/add_llm_provider_modal.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Provider Name cannot be empty",
                "Provider Name is already taken by another provider",
                "API URL cannot be empty",
                "API Key cannot be empty",
                "Model Names must be unique",
            },
        )
        self.assertEqual(
            by_source["Provider Name cannot be empty"].kind,
            "llm_provider_validation_error",
        )

    def test_extracts_skill_creator_user_facing_errors(self) -> None:
        source = "\n".join(
            [
                "fn recompute_body_error(&mut self, cx: &App) {",
                '    self.body_error = Some("Body is required.");',
                "}",
                "fn open_install_review(&mut self, content: String) {",
                '    self.save_error = Some(SharedString::from(format!("Couldn\\\'t read shared skill: {err}")));',
                "}",
                "fn github_raw_url(input: &str) -> Result<String> {",
                '    let url = Url::parse(input.trim()).context("Enter a valid GitHub URL")?;',
                '    anyhow::bail!("Paste a GitHub .md URL");',
                '    anyhow::bail!("Paste a GitHub blob URL that points to a .md file");',
                "}",
                "async fn write_skill_to_disk() -> Result<PathBuf> {",
                '    anyhow::bail!("A skill named \\"{name}\\" already exists at {}. Pick a different name.", skill_dir.display());',
                r'''    anyhow::bail!("A file (not a skill directory) already exists at {}. \
                 Delete it or pick a different skill name.", skill_dir.display());''',
                '    fs.create_dir(&skill_dir).await.with_context(|| format!("failed to create skill directory {}", skill_dir.display()))?;',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_ui/src/pages/skill_creator.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Body is required.",
                "Couldn't read shared skill: {err}",
                "Enter a valid GitHub URL",
                "Paste a GitHub .md URL",
                "Paste a GitHub blob URL that points to a .md file",
                'A skill named "{name}" already exists at {}. Pick a different name.',
                "A file (not a skill directory) already exists at {}. Delete it or pick a different skill name.",
                "failed to create skill directory {}",
            },
        )
        self.assertEqual(by_source["Body is required."].kind, "skill_creator_error")

    def test_extracts_thread_import_status_tooltips_and_errors(self) -> None:
        source = "\n".join(
            [
                "impl AgentImportStatus {",
                "    fn tooltip_text(&self) -> Option<SharedString> {",
                "        match self {",
                '            Self::Loading => Some("Fetching Sessions…".into()),',
                '            Self::Unsupported => Some("Importing threads from this agent is not possible as it doesn\\\'t support ACP\\\'s session/list capability.".into()),',
                '            Self::Error(error) => Some(format!("Failed to fetch sessions: {error}").into()),',
                "        }",
                "    }",
                "}",
                "fn fetch_sessions(&mut self) {",
                '    self.mark_all_agents_failed("Could not find workspace to import from.");',
                '    self.mark_all_agents_failed("Did not find any workspaces to import from.");',
                '    let fallback = "Failed to list sessions.".into();',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/thread_import.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Fetching Sessions…",
                "Importing threads from this agent is not possible as it doesn't support ACP's session/list capability.",
                "Failed to fetch sessions: {error}",
                "Could not find workspace to import from.",
                "Did not find any workspaces to import from.",
                "Failed to list sessions.",
            },
        )
        self.assertEqual(by_source["Fetching Sessions…"].kind, "thread_import_status")

    def test_extracts_rate_prediction_tooltip_fragments(self) -> None:
        source = "\n".join(
            [
                "fn render_shown_completions(&self) {",
                "    let (icon_name, icon_color, tooltip_text) = match state {",
                '        (true, _) => (IconName::Check, Color::Success, "Rated Prediction"),',
                '        (false, true) => (IconName::File, Color::Muted, "No Edits Produced"),',
                '        (false, false) => (IconName::FileDiff, Color::Accent, "Edits Available"),',
                "    };",
                "    let (trigger_icon, trigger_tooltip) = match completion.trigger {",
                '        PredictEditsRequestTrigger::Testing => (IconName::Debug, "Testing"),',
                '        PredictEditsRequestTrigger::DiagnosticNavigation => (IconName::ArrowRight, "Diagnostic Navigation"),',
                '        PredictEditsRequestTrigger::LSPCompletionAccepted => (IconName::Code, "LSP Completion Accepted"),',
                '        PredictEditsRequestTrigger::Other => (IconName::CircleHelp, "Other"),',
                "    };",
                '    Tooltip::text(format!("{tooltip_text} • Trigger: {trigger_tooltip}"));',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/edit_prediction_ui/src/rate_prediction_modal.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Rated Prediction",
                "No Edits Produced",
                "Edits Available",
                "Testing",
                "Diagnostic Navigation",
                "LSP Completion Accepted",
                "Other",
                "{tooltip_text} • Trigger: {trigger_tooltip}",
            },
        )
        self.assertEqual(by_source["Testing"].kind, "prediction_trigger_label")

    def test_extracts_file_permalink_error_fragments_only_in_workspace(self) -> None:
        source = '''fn show_file_permalink(copy: bool) {
            let action = if copy { "copy file permalink" } else { "open file permalink" };
            let internal_id = "file-permalink-action";
        }'''
        occurrences = extract_ui_strings_from_source(
            source, relative_path="crates/workspace/src/workspace.rs"
        )
        self.assertEqual(
            {item.source for item in occurrences},
            {"copy file permalink", "open file permalink"},
        )
        self.assertTrue(all(item.kind == "status_toast_fragment" for item in occurrences))
        self.assertEqual(
            extract_ui_strings_from_source(source, relative_path="crates/other/src/lib.rs"),
            [],
        )

    def test_extracts_workspace_error_actions(self) -> None:
        source = "\n".join(
            [
                "impl ErrorAction {",
                "    pub fn dismiss() -> Self {",
                '        Self { label: "Dismiss".into(), handler: ErrorActionHandler::Dismiss }',
                "    }",
                "}",
                "impl WorkspaceError for PortalError {",
                "    fn primary_message(&self) -> SharedString {",
                '        "Couldn\'t load release notes".into()',
                "    }",
                "    fn secondary_message(&self) -> SharedString {",
                '        format!("Dev extension \'{extension_id}\' is not installed.").into()',
                "    }",
                "    fn primary_action(&self) -> ErrorAction {",
                '        ErrorAction::link("See docs", "https://zed.dev/docs/linux#i-cant-open-any-files")',
                "    }",
                "    fn secondary_action(&self) -> ErrorAction {",
                '        ErrorAction::new("Install Dev Extension", InstallDevExtension)',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/workspace/src/workspace_error.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Dismiss",
                "Couldn't load release notes",
                "Dev extension '{extension_id}' is not installed.",
                "See docs",
                "Install Dev Extension",
            },
        )
        self.assertEqual(by_source["Couldn't load release notes"].kind, "workspace_error_message")
        self.assertEqual(by_source["See docs"].kind, "workspace_error_action")

    def test_extracts_worktree_picker_dynamic_create_and_section_labels(self) -> None:
        source = "\n".join(
            [
                "fn update_matches(&mut self) {",
                '    matches.push(WorktreeEntry::SectionHeader("This Window".into()));',
                '    let default_label = format!("Create new worktree based on {branch_label}");',
                '    let label = format!("Create \\"{name}\\" based on {branch_label}");',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui_core/src/worktree_picker.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "This Window",
                'Create "{name}" based on {branch_label}',
                "Create new worktree based on {branch_label}",
            },
        )
        self.assertEqual(by_source["This Window"].kind, "git_worktree_picker_section")

    def test_extracts_worktree_picker_force_delete_prompt_and_disabled_reasons(self) -> None:
        source = "\n".join(
            [
                "fn dirty_worktree_force_delete_prompt(display_name: &str) -> String {",
                '    format!("Worktree \\"{display_name}\\" contains modified or untracked files. Force delete it?")',
                "}",
                "fn update_matches() {",
                '    let create_named_disabled_reason = Some("Cannot create a named worktree in a project with multiple repositories".into());',
                '    let other_disabled_reason = Some("A worktree with this name already exists".into());',
                "}",
                "fn prompt(window: &mut Window, cx: &mut App) {",
                '    window.prompt(PromptLevel::Warning, &prompt_message, None, &["Force Delete", "Cancel"], cx);',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui_core/src/worktree_picker.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertTrue(
            {
                'Worktree "{display_name}" contains modified or untracked files. Force delete it?',
                "Cannot create a named worktree in a project with multiple repositories",
                "A worktree with this name already exists",
                "Force Delete",
                "Cancel",
            }.issubset(by_source)
        )
        self.assertEqual(
            by_source[
                'Worktree "{display_name}" contains modified or untracked files. Force delete it?'
            ].kind,
            "prompt_message",
        )
        self.assertEqual(
            by_source[
                "Cannot create a named worktree in a project with multiple repositories"
            ].kind,
            "git_worktree_picker_disabled_reason",
        )

    def test_extracts_picker_delegate_placeholder_fields(self) -> None:
        debugger_source = "\n".join(
            [
                "fn new() -> Self {",
                "    Self {",
                '        placeholder_text: Arc::from("Select the process you want to attach the debugger to"),',
                "    }",
                "}",
            ]
        )
        task_source = "\n".join(
            [
                "fn build_placeholder(selected_kind: TaskTemplateKind) {",
                "    let placeholder_text = if selected_kind == TaskTemplateKind::Task {",
                '        Arc::from("Find a task, or run a command in the central pane")',
                "    } else {",
                '        Arc::from("Find a task, or run a command")',
                "    };",
                "}",
            ]
        )

        debugger_occurrences = extract_ui_strings_from_source(
            debugger_source,
            relative_path="crates/debugger_ui/src/attach_modal.rs",
        )
        task_occurrences = extract_ui_strings_from_source(
            task_source,
            relative_path="crates/tasks_ui/src/modal.rs",
        )

        by_source = {
            occurrence.source: occurrence
            for occurrence in [*debugger_occurrences, *task_occurrences]
        }
        self.assertEqual(
            set(by_source),
            {
                "Select the process you want to attach the debugger to",
                "Find a task, or run a command in the central pane",
                "Find a task, or run a command",
            },
        )
        self.assertEqual(
            by_source["Select the process you want to attach the debugger to"].kind,
            "placeholder",
        )

    def test_extracts_branch_and_project_validation_messages(self) -> None:
        branch_source = "\n".join(
            [
                "fn delete_branch(branch_name: &str) {",
                '    let prompt = format!("Branch \\"{branch_name}\\" is not fully merged. Force delete it?");',
                "}",
            ]
        )
        project_source = "\n".join(
            [
                "fn validate_new_path(file_name: &str) -> ValidationState {",
                '    return ValidationState::Error("File or directory name cannot be empty.".into());',
                '    return ValidationState::Warning("File or directory name contains leading or trailing whitespace.".into());',
                '    return ValidationState::Error(format!("File or directory \'{}\' already exists at location. Please choose a different name.", file_name).into());',
                "}",
            ]
        )

        branch_occurrences = extract_ui_strings_from_source(
            branch_source,
            relative_path="crates/git_ui/src/branch_picker.rs",
        )
        project_occurrences = extract_ui_strings_from_source(
            project_source,
            relative_path="crates/project_panel/src/project_panel.rs",
        )

        by_source = {
            occurrence.source: occurrence
            for occurrence in [*branch_occurrences, *project_occurrences]
        }
        self.assertEqual(
            set(by_source),
            {
                'Branch "{branch_name}" is not fully merged. Force delete it?',
                "File or directory name cannot be empty.",
                "File or directory name contains leading or trailing whitespace.",
                "File or directory '{}' already exists at location. Please choose a different name.",
            },
        )
        self.assertEqual(
            by_source[
                'Branch "{branch_name}" is not fully merged. Force delete it?'
            ].kind,
            "prompt_message",
        )
        self.assertEqual(
            by_source["File or directory name cannot be empty."].kind,
            "project_panel_validation",
        )

    def test_extracts_collab_notifications_quality_and_config_option_separators(
        self,
    ) -> None:
        collab_source = "\n".join(
            [
                "fn notify(user_name: &str) {",
                '    format!("{} wants to add you as a contact", requester.github_login);',
                '    format!("{} accepted your contact request", responder.github_login);',
                '    format!("{} invited you to join the #{channel_name} channel", inviter.github_login);',
                "}",
            ]
        )
        quality_source = "\n".join(
            [
                "fn label(quality: ConnectionQuality) -> &'static str {",
                "    match quality {",
                '        ConnectionQuality::Excellent => "Excellent",',
                '        ConnectionQuality::Good => "Good",',
                '        ConnectionQuality::Poor => "Poor",',
                '        ConnectionQuality::Lost => "Lost",',
                "    }",
                "}",
            ]
        )
        config_source = "\n".join(
            [
                "fn picker_entries() {",
                '    entries.push(ConfigOptionPickerEntry::Separator("Favorites".into()));',
                '    entries.push(ConfigOptionPickerEntry::Separator("All Options".into()));',
                "}",
            ]
        )

        collab_occurrences = extract_ui_strings_from_source(
            collab_source,
            relative_path="crates/collab_ui/src/collab_panel.rs",
        )
        quality_occurrences = extract_ui_strings_from_source(
            quality_source,
            relative_path="crates/title_bar/src/collab.rs",
        )
        config_occurrences = extract_ui_strings_from_source(
            config_source,
            relative_path="crates/agent_ui/src/config_options.rs",
        )

        by_source = {
            occurrence.source: occurrence
            for occurrence in [
                *collab_occurrences,
                *quality_occurrences,
                *config_occurrences,
            ]
        }
        self.assertEqual(
            set(by_source),
            {
                "{} wants to add you as a contact",
                "{} accepted your contact request",
                "{} invited you to join the #{channel_name} channel",
                "Excellent",
                "Good",
                "Poor",
                "Lost",
                "Favorites",
                "All Options",
            },
        )
        self.assertEqual(by_source["Excellent"].kind, "call_quality_label")
        self.assertEqual(by_source["Favorites"].kind, "picker_separator")

    def test_extracts_git_picker_stashes_tab_label(self) -> None:
        source = "\n".join(
            [
                "impl Display for GitPickerTab {",
                "    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {",
                "        let label = match self {",
                '            GitPickerTab::Branches => "Branches",',
                '            GitPickerTab::Stashes => "Stashes",',
                "        };",
                '        write!(f, "{}", label)',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui/src/git_picker.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Branches", "Stashes"})
        self.assertEqual(by_source["Stashes"].kind, "git_picker_tab")

    def test_extracts_rate_prediction_view_tabs_and_review_markers(self) -> None:
        source = "\n".join(
            [
                "impl RatePredictionView {",
                "    pub fn name(&self) -> &'static str {",
                "        match self {",
                '            Self::SuggestedEdits => "Suggested Edits",',
                '            Self::RawInput => "Recorded Events & Input",',
                "        }",
                "    }",
                "}",
                "fn insert_editable_region_markers() {",
                '    label: InlayHintLabel::String("╭─ editable region start\\n".into()),',
                '    label: InlayHintLabel::String("\\n╰─ editable region end".into()),',
                "}",
                "fn formatted_inputs() {",
                '    write!(&mut formatted_inputs, "## Events\\n\\n").unwrap();',
                '    write!(&mut formatted_inputs, "## Related files\\n\\n").unwrap();',
                '    write!(&mut formatted_inputs, "## Cursor Excerpt\\n\\n").unwrap();',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/edit_prediction_ui/src/rate_prediction_modal.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertTrue(
            {
                "Suggested Edits",
                "Recorded Events & Input",
                "╭─ editable region start\n",
                "\n╰─ editable region end",
                "## Events\n\n",
                "## Related files\n\n",
                "## Cursor Excerpt\n\n",
            }.issubset(by_source)
        )
        self.assertEqual(by_source["Suggested Edits"].kind, "tab_title")
        self.assertEqual(
            by_source["╭─ editable region start\n"].kind,
            "inlay_hint_label",
        )
        self.assertEqual(by_source["## Events\n\n"].kind, "markdown_section_heading")

    def test_extracts_threads_archive_bucket_labels(self) -> None:
        source = "\n".join(
            [
                "impl TimeBucket {",
                "    fn label(&self) -> &'static str {",
                "        match self {",
                '            TimeBucket::Today => "Today",',
                '            TimeBucket::Yesterday => "Yesterday",',
                '            TimeBucket::ThisWeek => "This Week",',
                '            TimeBucket::PastWeek => "Past Week",',
                '            TimeBucket::Older => "Older",',
                "        }",
                "    }",
                "}",
                "fn render(bucket: TimeBucket) {",
                "    Label::new(bucket.label());",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/threads_archive_view.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertTrue(
            {"Today", "Yesterday", "This Week", "Past Week", "Older"}.issubset(
                by_source
            )
        )
        self.assertEqual(by_source["This Week"].kind, "archive_bucket_label")

    def test_extracts_profile_selector_documentation_asides(self) -> None:
        source = "\n".join(
            [
                "fn documentation(candidate: &ProfileCandidate) -> Option<&'static str> {",
                "    match candidate.id.as_str() {",
                '        builtin_profiles::WRITE => Some("Get help to write anything."),',
                '        builtin_profiles::ASK => Some("Chat about your codebase."),',
                '        builtin_profiles::MINIMAL => Some("Chat about anything with no tools."),',
                "        _ => None,",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/profile_selector.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Get help to write anything.",
                "Chat about your codebase.",
                "Chat about anything with no tools.",
            },
        )
        self.assertEqual(
            by_source["Get help to write anything."].kind,
            "documentation_aside",
        )

    def test_extracts_configure_context_server_modal_indirect_ui_text(self) -> None:
        source = "\n".join(
            [
                "fn render_modal_description(&self) -> AnyElement {",
                '    const MODAL_DESCRIPTION: &str = "Check the server docs for required arguments and environment variables."; ',
                "    Label::new(MODAL_DESCRIPTION).into_any_element()",
                "}",
                "fn render_tab_bar(&self) -> AnyElement {",
                "    let tab = |label: &'static str, active: bool| div().child(label);",
                '    tab("Local", true);',
                '    tab("Remote", false);',
                "}",
                "fn parse_input(text: &str) -> Result<()> {",
                '    let object = value.as_object().context("Expected object")?;',
                '    anyhow::ensure!(object.len() == 1, "Expected exactly one key-value pair");',
                '    anyhow::bail!("Expected exactly one context server configuration");',
                "}",
                "fn wait_for_context_server() {",
                '    Err("Context server stopped running".into());',
                '    Err(Arc::from("Context server store was dropped"));',
                '    Err(Arc::from(format!("Timed out waiting for context server `{}` to start. Check the Zed log for details.", context_server_id)));',
                "}",
                "fn render_error(error: SharedString) {",
                "    Label::new(error);",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/agent_configuration/configure_context_server_modal.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertTrue(
            {
                "Check the server docs for required arguments and environment variables.",
                "Local",
                "Remote",
                "Expected object",
                "Expected exactly one key-value pair",
                "Expected exactly one context server configuration",
                "Context server stopped running",
                "Context server store was dropped",
                "Timed out waiting for context server `{}` to start. Check the Zed log for details.",
            }.issubset(by_source)
        )
        self.assertEqual(
            by_source[
                "Check the server docs for required arguments and environment variables."
            ].kind,
            "context_server_modal_description",
        )
        self.assertEqual(by_source["Local"].kind, "context_server_modal_tab")
        self.assertEqual(by_source["Expected object"].kind, "context_server_modal_error")

    def test_extracts_time_format_strings_without_layout_templates(self) -> None:
        source = "\n".join(
            [
                "fn format_absolute_timestamp(timestamp: OffsetDateTime, reference: OffsetDateTime) -> String {",
                '    format!("Today at {}", format_absolute_time(timestamp));',
                '    format!("Yesterday at {}", format_absolute_time(timestamp));',
                '    format!("{} {}", format_absolute_date(timestamp, reference, true), format_absolute_time(timestamp));',
                "}",
                "fn format_relative_time(timestamp: OffsetDateTime, reference: OffsetDateTime) -> Option<String> {",
                '    Some("Just now".to_string());',
                '    Some("1 minute ago".to_string());',
                '    Some(format!("{} minutes ago", minutes));',
                '    Some(format!("{}:{:02} {}", hour, minute, meridiem));',
                "}",
                "fn format_relative_date(timestamp: OffsetDateTime, reference: OffsetDateTime) -> String {",
                '    "Today".to_string();',
                '    "Yesterday".to_string();',
                '    format!("{} days ago", days);',
                '    format!("{years} years ago");',
                "}",
                "fn format_compound_year_month(month_diff: usize) -> String {",
                '    let year_unit = if years == 1 { "year" } else { "years" };',
                '    let month_unit = if months == 1 { "month" } else { "months" };',
                '    format!("{years} {year_unit} ago");',
                '    format!("{years} {year_unit}, {months} {month_unit} ago");',
                "}",
                "#[cfg(test)]",
                "mod tests {",
                "    fn test_format_timestamp() {",
                '        assert_eq!(format_timestamp(), "Today at 15:30");',
                '        assert_eq!(format_relative_date(), "2 years ago");',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/time_format/src/time_format.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Today at {}",
                "Yesterday at {}",
                "Just now",
                "1 minute ago",
                "{} minutes ago",
                "Today",
                "Yesterday",
                "{} days ago",
                "{years} years ago",
                "year",
                "years",
                "month",
                "months",
                "{years} {year_unit} ago",
                "{years} {year_unit}, {months} {month_unit} ago",
            },
        )

    def test_extracts_workspace_welcome_untitled_project_name(self) -> None:
        source = "\n".join(
            [
                "fn project_name(paths: &PathList) -> String {",
                '    let joined = paths.paths().join(", ");',
                "    if joined.is_empty() {",
                '        "Untitled".to_string()',
                "    } else {",
                "        joined",
                "    }",
                "}",
                "#[cfg(test)]",
                "mod tests {",
                "    fn test_project_name_empty() {",
                '        assert_eq!(project_name(&paths), "Untitled");',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/workspace/src/welcome.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Untitled"})
        self.assertEqual(by_source["Untitled"].call, "project_name")
        self.assertEqual(by_source["Untitled"].kind, "project_name_fallback")

    def test_extracts_outline_external_file_fallback_names(self) -> None:
        source = "\n".join(
            [
                "fn render_external_file(buffer_snapshot: Option<BufferSnapshot>) {",
                "    let (icon, name) = match buffer_snapshot {",
                '        Some(buffer_snapshot) => (None, "main.rs".to_string()),',
                '        None => (None, "Untitled".to_string()),',
                "    };",
                "    let (icon, name) = match self.buffer_snapshot_for_id(buffer_id, cx) {",
                "        Some(buffer_snapshot) => match buffer_snapshot.file() {",
                '            Some(file) => (None, "main.rs".to_string()),',
                '            None => (None, "Untitled".to_string()),',
                "        },",
                '        None => (None, "Unknown buffer".to_string()),',
                "    };",
                "    HighlightedLabel::new(name, vec![]);",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/outline_panel/src/outline_panel.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Untitled", "Unknown buffer"})
        self.assertEqual(by_source["Untitled"].call, "outline_external_file_name")
        self.assertEqual(by_source["Untitled"].kind, "outline_external_file_label")
        self.assertEqual(by_source["Unknown buffer"].kind, "outline_external_file_label")

    def test_extracts_agent_feedback_and_model_not_available_text(self) -> None:
        completion_source = "\n".join(
            [
                "impl PromptLocalCommand {",
                "    fn keyword(&self) -> &'static str {",
                '        match self { Self::ThumbsUp => "helpful", Self::ThumbsDown => "not-helpful" }',
                "    }",
                "    fn label(&self) -> &'static str {",
                '        match self { Self::ThumbsUp => "Positive Feedback", Self::ThumbsDown => "Negative Feedback" }',
                "    }",
                "    fn description(&self) -> &'static str {",
                "        match self {",
                '            Self::ThumbsUp => "Rate this response as helpful. Sends the current conversation to the Zed team.",',
                '            Self::ThumbsDown => "Rate this response as not helpful. Sends the current conversation to the Zed team.",',
                "        }",
                "    }",
                "}",
            ]
        )
        completion_occurrences = extract_ui_strings_from_source(
            completion_source,
            "crates/agent_ui/src/completion_provider.rs",
        )
        completion_expected = {
            "Positive Feedback": (
                "PromptLocalCommand.label",
                "prompt_local_command_label",
            ),
            "Negative Feedback": (
                "PromptLocalCommand.label",
                "prompt_local_command_label",
            ),
            "Rate this response as helpful. Sends the current conversation to the Zed team.": (
                "PromptLocalCommand.description",
                "prompt_local_command_description",
            ),
            "Rate this response as not helpful. Sends the current conversation to the Zed team.": (
                "PromptLocalCommand.description",
                "prompt_local_command_description",
            ),
        }
        self.assertEqual(
            {
                occurrence.source: (occurrence.call, occurrence.kind)
                for occurrence in completion_occurrences
            },
            completion_expected,
        )
        self.assertNotIn(
            "helpful",
            {occurrence.source for occurrence in completion_occurrences},
        )
        self.assertNotIn(
            "not-helpful",
            {occurrence.source for occurrence in completion_occurrences},
        )

        model_source = "\n".join(
            [
                "fn render_model_not_available_error() {",
                "    let values = (",
                '        format!("Failed to authenticate with {} provider", provider.name()),',
                '        "Open the settings to configure the selected provider",',
                '        format!("Model {} was not found", model),',
                '        "You may need to reconfigure authentication for this provider",',
                '        format!("Provider {} was not found", provider),',
                '        "Open the settings to configure providers",',
                '        "No model selected",',
                '        "Choose a different model or configure other providers to get started",',
                '        "No model selected",',
                '        "Configure a provider to get started",',
                '        "configure-llm-provider",',
                "    );",
                "}",
            ]
        )
        model_occurrences = extract_ui_strings_from_source(
            model_source,
            "crates/agent_ui/src/conversation_view/thread_view.rs",
        )
        model_by_source = {}
        for occurrence in model_occurrences:
            model_by_source.setdefault(occurrence.source, []).append(occurrence)

        expected_titles = {
            "Failed to authenticate with {} provider",
            "Model {} was not found",
            "Provider {} was not found",
            "No model selected",
        }
        expected_descriptions = {
            "Open the settings to configure the selected provider",
            "You may need to reconfigure authentication for this provider",
            "Open the settings to configure providers",
            "Choose a different model or configure other providers to get started",
            "Configure a provider to get started",
        }
        self.assertEqual(set(model_by_source), expected_titles | expected_descriptions)
        self.assertEqual(len(model_occurrences), 10)
        self.assertEqual(len(model_by_source["No model selected"]), 2)
        for source in expected_titles:
            for occurrence in model_by_source[source]:
                self.assertEqual(occurrence.call, "render_model_not_available_error")
                self.assertEqual(occurrence.kind, "callout_title")
        for source in expected_descriptions:
            self.assertEqual(
                model_by_source[source][0].call,
                "render_model_not_available_error",
            )
            self.assertEqual(model_by_source[source][0].kind, "callout_description")

    def test_extracts_editor_gutter_and_update_tooltips(self) -> None:
        editor_source = "\n".join(
            [
                "impl GutterButtonIntent {",
                "    fn as_str(&self) -> &'static str {",
                "        match self {",
                '            Self::SetBookmark => "Set Bookmark",',
                '            Self::SetBreakpoint => "Set Breakpoint",',
                "        }",
                "    }",
                "}",
                "impl GutterButtonTooltip {",
                "    fn meta_text(&self, cx: &App) -> String {",
                '        const RIGHT_CLICK_HINT: &str = "right-click for more options";',
                "        let secondary = match self.secondary {",
                '            GutterButtonIntent::SetBookmark => "bookmark",',
                '            GutterButtonIntent::SetBreakpoint => "breakpoint",',
                "        };",
                '        let unrelated = "bookmark";',
                '        format!(',
                '            "{}-click to add a {secondary}\\n{RIGHT_CLICK_HINT}",',
                '            modifier_as_text.display(cx.platform_info().os)',
                '        )',
                "    }",
                "}",
            ]
        )
        editor_occurrences = extract_ui_strings_from_source(
            editor_source,
            "crates/editor/src/editor.rs",
        )
        editor_expected = {
            "Set Bookmark": ("GutterButtonIntent.as_str", "tooltip"),
            "Set Breakpoint": ("GutterButtonIntent.as_str", "tooltip"),
            "right-click for more options": (
                "GutterButtonTooltip.meta_text",
                "tooltip_meta",
            ),
            "breakpoint": ("GutterButtonTooltip.meta_text", "tooltip_meta"),
            "bookmark": ("GutterButtonTooltip.meta_text", "tooltip_meta"),
            "{}-click to add a {secondary}\n{RIGHT_CLICK_HINT}": (
                "meta_text.ui",
                "tooltip_meta",
            ),
        }
        self.assertEqual(len(editor_occurrences), 6)
        self.assertEqual(
            {
                occurrence.source: (occurrence.call, occurrence.kind)
                for occurrence in editor_occurrences
            },
            editor_expected,
        )

        update_source = "\n".join(
            [
                "fn version_tooltip_message(version: &Version) -> String {",
                '    format!("Update to Version: {version}")',
                "}",
            ]
        )
        update_occurrences = extract_ui_strings_from_source(
            update_source,
            "crates/title_bar/src/update_version.rs",
        )
        self.assertEqual(
            [
                (occurrence.source, occurrence.call, occurrence.kind)
                for occurrence in update_occurrences
            ],
            [
                (
                    "Update to Version: {version}",
                    "UpdateVersion.version_tooltip_message",
                    "tooltip",
                )
            ],
        )
        self.assertEqual(
            extract_ui_strings_from_source(
                update_source,
                "crates/example/src/update_version.rs",
            ),
            [],
        )

    def test_extracts_current_version_status_and_error_text(self) -> None:
        context_server_source = "\n".join(
            [
                "fn resolve_auth_required() {",
                '    log::warn!("{id} received 401 with a static Authorization header configured");',
                "    let static_error = ContextServerState::Error {",
                '        error: "Server returned 401 Unauthorized. Check your configured Authorization header."',
                "            .into(),",
                "    };",
                '    log::error!("{id} got OAuth 401 on a non-HTTP transport");',
                "    let transport_error = ContextServerState::Error {",
                '        error: "Server returned 401 Unauthorized on a non-HTTP transport".into(),',
                "    };",
                '    let internal_copy = "Server returned 401 Unauthorized. Check your configured Authorization header.";',
                "}",
            ]
        )
        context_server_occurrences = extract_ui_strings_from_source(
            context_server_source,
            "crates/project/src/context_server_store.rs",
        )
        self.assertEqual(
            [
                (occurrence.source, occurrence.call, occurrence.kind)
                for occurrence in context_server_occurrences
            ],
            [
                (
                    "Server returned 401 Unauthorized. Check your configured Authorization header.",
                    "resolve_auth_required",
                    "context_server_error",
                ),
                (
                    "Server returned 401 Unauthorized on a non-HTTP transport",
                    "resolve_auth_required",
                    "context_server_error",
                )
            ],
        )

        bedrock_source = "\n".join(
            [
                "fn map_mantle_error() {",
                "    let permission = format!(",
                '        "Bedrock Mantle denied this request for {}. Mantle-only models require IAM \\',
                '         permissions for the `bedrock-mantle` endpoint (for example via the \\',
                '         `AmazonBedrockMantleInferenceAccess` managed policy) in addition to whatever \\',
                '         permissions your existing Bedrock credentials already have.",',
                "        model.display_name(),",
                "    );",
                "}",
                "fn stream_completion() {",
                "    let region = anyhow!(",
                '        "{display_name} is not available in {region} because Bedrock Mantle isn\'t offered \\',
                '         there. Try switching to one of the following regions: {supported}."',
                "    );",
                '    let internal = "bedrock-mantle";',
                "}",
            ]
        )
        bedrock_occurrences = extract_ui_strings_from_source(
            bedrock_source,
            "crates/language_models/src/provider/bedrock.rs",
        )
        expected_bedrock_sources = {
            (
                "Bedrock Mantle denied this request for {}. Mantle-only models require IAM "
                "permissions for the `bedrock-mantle` endpoint (for example via the "
                "`AmazonBedrockMantleInferenceAccess` managed policy) in addition to whatever "
                "permissions your existing Bedrock credentials already have."
            ),
            (
                "{display_name} is not available in {region} because Bedrock Mantle isn't offered "
                "there. Try switching to one of the following regions: {supported}."
            ),
        }
        self.assertEqual(
            {occurrence.source for occurrence in bedrock_occurrences},
            expected_bedrock_sources,
        )
        self.assertEqual(len(bedrock_occurrences), 2)
        for occurrence in bedrock_occurrences:
            self.assertEqual(occurrence.call, "BedrockMantle.user_error")
            self.assertEqual(occurrence.kind, "provider_model_error")

        keymap_source = "\n".join(
            [
                "operation",
                '    .map_err(|err| err.context("Could not save updated keybinding"))?;',
                'telemetry::event!("Keybinding Updated");',
            ]
        )
        keymap_occurrences = extract_ui_strings_from_source(
            keymap_source,
            "crates/keymap_editor/src/keymap_editor.rs",
        )
        self.assertEqual(
            [
                (occurrence.source, occurrence.call, occurrence.kind)
                for occurrence in keymap_occurrences
            ],
            [
                (
                    "Could not save updated keybinding",
                    "InputError.context",
                    "input_error",
                )
            ],
        )

    def test_extracts_current_version_existing_key_occurrences(self) -> None:
        completion_source = "\n".join(
            [
                "let group = CompletionGroup {",
                '    key: "local-commands".into(),',
                '    label: Some("Actions".into()),',
                "};",
                'let internal = "Actions";',
            ]
        )
        completion_occurrences = extract_ui_strings_from_source(
            completion_source,
            "crates/agent_ui/src/completion_provider.rs",
        )
        self.assertEqual(
            [
                (occurrence.source, occurrence.call, occurrence.kind)
                for occurrence in completion_occurrences
            ],
            [("Actions", "CompletionGroup.label", "completion_group_label")],
        )

        toast_source = "\n".join(
            [
                'self.show_local_command_toast("Thanks for your feedback!", cx);',
                'Tooltip::text("Thanks for your feedback!");',
            ]
        )
        toast_occurrences = extract_ui_strings_from_source(
            toast_source,
            "crates/agent_ui/src/conversation_view/thread_view.rs",
        )
        self.assertEqual(
            [
                (occurrence.source, occurrence.call, occurrence.kind)
                for occurrence in toast_occurrences
            ],
            [
                (
                    "Thanks for your feedback!",
                    "show_local_command_toast",
                    "status_toast",
                ),
                ("Thanks for your feedback!", "Tooltip::text", "tooltip"),
            ],
        )

        copilot_source = "\n".join(
            [
                "titlebar: Some(gpui::TitlebarOptions {",
                '    title: Some("Use GitHub Copilot in Zed".into()),',
                "}),",
                'Headline::new("Use GitHub Copilot in Zed");',
            ]
        )
        copilot_occurrences = extract_ui_strings_from_source(
            copilot_source,
            "crates/copilot_ui/src/sign_in.rs",
        )
        self.assertEqual(
            [
                (occurrence.source, occurrence.call, occurrence.kind)
                for occurrence in copilot_occurrences
            ],
            [
                ("Use GitHub Copilot in Zed", "Headline::new", "headline"),
                (
                    "Use GitHub Copilot in Zed",
                    "TitlebarOptions.title",
                    "window_title",
                ),
            ],
        )

        branch_diff_source = "\n".join(
            [
                "fn deploy_branch_diff() {",
                '    telemetry::event!("Git Branch Diff Opened");',
                "    window.spawn(cx, async move |_cx| {",
                '        let result: Result<()> = Err(anyhow!("No active repository"));',
                "        result",
                "    }).detach_and_notify_err(workspace, window, cx);",
                "    window.spawn(cx, async move |_cx| {",
                '        task.context("Could not determine default branch")?;',
                "        anyhow::Ok(())",
                "    }).detach_and_notify_err(workspace, window, cx);",
                "}",
                "fn compare_with_branch() {",
                "    window.spawn(cx, async move |_cx| {",
                '        let result: Result<()> = Err(anyhow!("No active repository"));',
                "        result",
                "    }).detach_and_notify_err(workspace, window, cx);",
                "}",
                "fn internal_error() {",
                '    let outside_sink = anyhow!("No active repository");',
                "}",
                "#[cfg(test)]",
                "fn new_with_default_branch() {",
                '    let result: Result<()> = Err(anyhow!("No active repository"));',
                '    task.context("Could not determine default branch")?;',
                "}",
            ]
        )
        branch_diff_occurrences = extract_ui_strings_from_source(
            branch_diff_source,
            "crates/git_ui/src/branch_diff.rs",
        )
        self.assertEqual(
            [
                (occurrence.source, occurrence.call, occurrence.kind)
                for occurrence in branch_diff_occurrences
            ],
            [
                ("No active repository", "git_user_error", "notification_error"),
                (
                    "Could not determine default branch",
                    "git_user_error",
                    "notification_error",
                ),
                ("No active repository", "git_user_error", "notification_error"),
            ],
        )

        for relative_path, label in {
            "crates/git_ui/src/staged_diff.rs": "Staged Changes",
            "crates/git_ui/src/unstaged_diff.rs": "Unstaged Changes",
        }.items():
            with self.subTest(relative_path=relative_path):
                tab_source = "\n".join(
                    [
                        "fn tab_tooltip_text(&self) -> Option<SharedString> {",
                        f'    Some("{label}".into())',
                        "}",
                        "fn tab_content_text(&self) -> SharedString {",
                        f'    "{label}".into()',
                        "}",
                        "#[cfg(test)]",
                        "fn test_tab_text() {",
                        f'    assert_eq!(tab_content_text(), "{label}");',
                        "}",
                    ]
                )
                tab_occurrences = extract_ui_strings_from_source(tab_source, relative_path)
                self.assertEqual(
                    [
                        (occurrence.source, occurrence.call, occurrence.kind)
                        for occurrence in tab_occurrences
                    ],
                    [
                        (label, "tab_tooltip_text", "tab_tooltip"),
                        (label, "tab_content_text", "tab_title"),
                    ],
                )

    def test_ignores_format_distance_composition_strings(self) -> None:
        source = "\n".join(
            [
                "fn distance_string(distance: i64, include_seconds: bool, add_suffix: bool, hide_prefix: bool) -> String {",
                '    let suffix = if distance < 0 { " from now" } else { " ago" };',
                '    let string = if hide_prefix { "a minute" } else { "less than a minute" }.to_string();',
                '    format!("{} minutes", minutes);',
                '    format!("almost {} years", years + 1);',
                '    format!("{}{}", string, suffix);',
                "}",
                "#[cfg(test)]",
                "mod tests {",
                "    fn test_format_distance() {",
                '        assert_eq!("about 2 hours from now", format_distance());',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/ui/src/utils/format_distance.rs",
        )

        self.assertEqual({occurrence.source for occurrence in occurrences}, set())

    def test_extracts_moved_mcp_tool_title_formatter(self) -> None:
        source = "\n".join(
            [
                "fn format_mcp_initial_title(tool_name: &str, input: &Value) -> String {",
                "    if let Some(preview) = preview(input) {",
                '        format!("Run MCP tool `{}` {}", tool_name, preview)',
                "    } else {",
                '        format!("Run MCP tool `{}`", tool_name)',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent/src/tools/context_server_registry.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Run MCP tool `{}` {}", "Run MCP tool `{}`"},
        )

    def test_extracts_terminal_truncation_tooltips_passed_through_header(self) -> None:
        source = "\n".join(
            [
                "fn render_terminal_tool_call(truncated_output: bool) {",
                "    let truncated_tooltip = truncated_output.then(|| {",
                "        if output_is_too_long {",
                '            format!("Output exceeded terminal max lines and was truncated, the model received the first {}.", size)',
                "        } else if let Some(output) = output {",
                '            format!("Output is {} long, and to avoid unexpected token usage, only {} was sent back to the agent.", original, sent)',
                "        } else {",
                '            "Output was truncated".to_string()',
                "        }",
                "    });",
                "    header.when_some(truncated_tooltip, |header, tooltip| header.truncated(tooltip));",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/conversation_view/thread_view.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Output exceeded terminal max lines and was truncated, the model received the first {}.",
                "Output is {} long, and to avoid unexpected token usage, only {} was sent back to the agent.",
                "Output was truncated",
            },
        )

    def test_extracts_commit_context_menu_header_local_binding(self) -> None:
        source = "\n".join(
            [
                "fn commit_context_menu(ref_name: Option<&str>) {",
                "    let header = match ref_name {",
                '        Some(ref_name) => format!("Ref {ref_name}"),',
                '        None => format!("Commit {sha_short}"),',
                "    };",
                "    context_menu.header(header);",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui/src/commit_context_menu.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Ref {ref_name}", "Commit {sha_short}"},
        )

    def test_extracts_git_history_placeholder_helper_arguments(self) -> None:
        source = "\n".join(
            [
                "fn render_history_tab() {",
                '    Self::render_history_placeholder("No repository found");',
                '    Self::render_history_placeholder("Failed to load commit history");',
                '    Self::render_history_placeholder("Loading Commit History…");',
                '    Self::render_history_placeholder("No commits yet");',
                '    Self::render_history_placeholder("Failed to load commits");',
                "}",
                "fn render_history_placeholder(message: &'static str) {",
                "    Label::new(message);",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui/src/git_panel.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "No repository found",
                "Failed to load commit history",
                "Loading Commit History…",
                "No commits yet",
                "Failed to load commits",
            },
        )

    def test_extracts_collab_update_button_tooltip_formatters(self) -> None:
        source = "\n".join(
            [
                "impl UpdateButton {",
                "    pub fn version_tooltip_message(version: impl Display) -> String {",
                '        format!("Update to Version: {version}")',
                "    }",
                "    pub fn downloading_tooltip_message(progress: f32) -> String {",
                '        format!("{message} ({:.0}% downloaded)", progress)',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/ui/src/components/collab/update_button.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Update to Version: {version}", "{message} ({:.0}% downloaded)"},
        )

    def test_extracts_branch_filter_labels(self) -> None:
        source = "\n".join(
            [
                "impl BranchFilter {",
                "    fn label(self) -> &'static str {",
                "        match self {",
                '            Self::All => "All Branches",',
                '            Self::Local => "Local Branches",',
                '            Self::Remote => "Remote Branches",',
                "        }",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui/src/branch_picker.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"All Branches", "Local Branches", "Remote Branches"},
        )

    def test_extracts_lsp_location_picker_messages(self) -> None:
        source = "\n".join(
            [
                "impl LspLocationKind {",
                "    fn placeholder(self) -> &'static str {",
                "        match self {",
                '            Self::References => "Filter references…",',
                '            Self::Definitions => "Filter definitions…",',
                '            Self::Implementations => "Filter implementations…",',
                "        }",
                "    }",
                "    fn empty_message(self) -> &'static str {",
                "        match self {",
                '            Self::References => "No references found",',
                '            Self::Definitions => "No definitions found",',
                '            Self::Implementations => "No implementations found",',
                "        }",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/lsp_locations/src/lsp_locations.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Filter references…",
                "Filter definitions…",
                "Filter implementations…",
                "No references found",
                "No definitions found",
                "No implementations found",
            },
        )

    def test_extracts_new_rate_prediction_trigger_labels(self) -> None:
        source = "\n".join(
            [
                "fn render_trigger(trigger: Trigger) {",
                "    let trigger_tooltip = match trigger {",
                '        Trigger::EditorCreated => "Editor Created",',
                '        Trigger::ProviderChanged => "Provider Changed",',
                '        Trigger::UserInfoChanged => "User Info Changed",',
                '        Trigger::VimModeChanged => "Vim Mode Changed",',
                '        Trigger::SettingsChanged => "Settings Changed",',
                "    };",
                '    Tooltip::text(format!("Trigger: {trigger_tooltip}"));',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/edit_prediction_ui/src/rate_prediction_modal.rs",
        )

        self.assertTrue(
            {
                "Editor Created",
                "Provider Changed",
                "User Info Changed",
                "Vim Mode Changed",
                "Settings Changed",
            }.issubset({occurrence.source for occurrence in occurrences})
        )

    def test_extracts_diagnostics_aria_label_fragments(self) -> None:
        source = "\n".join(
            [
                "fn diagnostics_label(errors: usize, warnings: usize) {",
                '    let errors_label = format!("{errors} error{}", if errors == 1 { "" } else { "s" });',
                '    let warnings_label = format!("{warnings} warning{}", if warnings == 1 { "" } else { "s" });',
                "    button.aria_label(format!(\"{errors_label}, {warnings_label}\"));",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/diagnostics/src/items.rs",
        )

        self.assertTrue(
            {"{errors} error{}", "{warnings} warning{}"}.issubset(
                {occurrence.source for occurrence in occurrences}
            )
        )

    def test_extracts_tabular_data_filter_label_formatter(self) -> None:
        source = "\n".join(
            [
                "fn format_filter_label(value: Option<&str>, count: usize) -> String {",
                "    match value {",
                '        Some(s) => format!("{s} ({count})"),',
                '        None => format!("<null> ({count})"),',
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/tabular_data_preview/src/renderer/table_header.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"{s} ({count})", "<null> ({count})"},
        )

    def test_extracts_tabular_data_copy_tooltips(self) -> None:
        cases = (
            (
                "crates/tabular_data_preview/src/renderer/table_cell.rs",
                'with_copy_on_right_click(cell, content, "Right click to copy content");',
                "Right click to copy content",
            ),
            (
                "crates/tabular_data_preview/src/renderer/table_header.rs",
                'with_copy_on_right_click(cell, header, "Right click to copy column name");',
                "Right click to copy column name",
            ),
        )

        for relative_path, source, expected in cases:
            with self.subTest(relative_path=relative_path):
                occurrences = extract_ui_strings_from_source(source, relative_path=relative_path)
                self.assertEqual(
                    [(item.source, item.call, item.kind) for item in occurrences],
                    [(expected, "with_copy_on_right_click", "tooltip")],
                )

    def test_extracts_tabular_data_quick_action_tooltip(self) -> None:
        source = '("toggle-tabular-preview", "Preview Tabular Data", &OpenPreview);'

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/zed/src/zed/quick_action_bar/preview.rs",
        )

        self.assertEqual(
            [(item.source, item.call, item.kind) for item in occurrences],
            [("Preview Tabular Data", "QuickActionBar.preview", "tooltip")],
        )

    def test_extracts_text_finder_open_multiple_action(self) -> None:
        source = "\n".join(
            [
                "fn action_label(selected_count: usize) {",
                '    let label = if selected_count > 1 { "Open Multiple" } else { "Open File" };',
                "    PickerAction::button(label, action);",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/search/src/text_finder/delegate.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Open Multiple", "Open File"},
        )

    def test_extracts_skill_delete_prompt_fragments(self) -> None:
        source = "\n".join(
            [
                "fn delete_prompt(scope: Scope) {",
                "    let (skill_scope, shared_scope) = match scope {",
                '        Scope::Project => ("project", "used in this project"),',
                '        Scope::Global => ("global", "on this machine"),',
                "    };",
                '    prompt(format!("Delete {skill_scope} skill?"), format!("This skill is {shared_scope}."));',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings_ui/src/pages/skills_setup.rs",
        )

        self.assertTrue(
            {"project", "global", "used in this project", "on this machine"}.issubset(
                {occurrence.source for occurrence in occurrences}
            )
        )

    def test_extracts_workspace_dock_aria_labels(self) -> None:
        source = "\n".join(
            [
                "fn render_dock(position: DockPosition) {",
                "    let (dock_element_id, dock_label) = match position {",
                '        DockPosition::Left => ("left-dock", "Left dock"),',
                '        DockPosition::Right => ("right-dock", "Right dock"),',
                '        DockPosition::Bottom => ("bottom-dock", "Bottom dock"),',
                "    };",
                "    div().when(dock_is_open, |this| {",
                "        this.role(Role::Complementary).aria_label(dock_label)",
                "    });",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/workspace/src/workspace.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Left dock", "Right dock", "Bottom dock"},
        )

    def test_extracts_askpass_signing_prompt(self) -> None:
        source = "\n".join(
            [
                "fn request_passphrase() {",
                '    askpass.send_prompt("Enter passphrase for your Git signing key:");',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/askpass/src/askpass.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Enter passphrase for your Git signing key:"},
        )

    def test_extracts_unicode_confusable_descriptions(self) -> None:
        descriptions = {
            "no-break space",
            "soft hyphen",
            "arabic letter mark",
            "mongolian vowel separator",
            "zero-width space",
            "zero-width non-joiner",
            "zero-width joiner",
            "left-to-right mark",
            "right-to-left mark",
            "left-to-right embedding",
            "right-to-left embedding",
            "pop directional formatting",
            "left-to-right override",
            "right-to-left override",
            "word joiner",
            "left-to-right isolate",
            "right-to-left isolate",
            "first strong isolate",
            "pop directional isolate",
            "ideographic space",
            "zero-width no-break space",
        }
        source = "\n".join(
            [
                "fn well_known_name(character: char) -> Option<&'static str> {",
                "    Some(match character {",
                *[
                    f'        {index} => "{description}",'
                    for index, description in enumerate(sorted(descriptions))
                ],
                "        _ => return None,",
                "    })",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/unicode_confusables.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            descriptions,
        )

    def test_composite_rule_claims_only_the_approved_format_literal(self) -> None:
        source = "\n".join(
            [
                "impl Render for TokenUsageTooltip {",
                "    fn render(&mut self) {",
                '        Label::new(format!("{} {}", left, right));',
                "        Button::new(",
                '            "open-project-rules",',
                "            format!(",
                '                "{} {}",',
                "                project_rules_count,",
                '                pluralize("project rule", project_rules_count)',
                "            ),",
                "        );",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/conversation_view/thread_view.rs",
        )
        generic = [occurrence for occurrence in occurrences if occurrence.source == "{} {}"]
        composite = [
            occurrence for occurrence in occurrences if occurrence.source == "{} project rules"
        ]

        self.assertEqual(len(generic), 1)
        self.assertEqual(len(composite), 1)
        self.assertEqual(composite[0].call, "Button::new")
        self.assertEqual(composite[0].kind, "button")
        self.assertEqual(composite[0].composite_rule_id, "agent.project_rules_count")
        self.assertIn("complete compact count label", composite[0].translation_note.lower())
        self.assertNotEqual(
            (generic[0].start_byte, generic[0].end_byte),
            (composite[0].start_byte, composite[0].end_byte),
        )

    def test_extracts_elicitation_validation_limits(self) -> None:
        source = "\n".join(
            [
                "fn validate(title: &str) {",
                '    return Err(format!("{title} is too long to validate safely"));',
                '    return Err(format!("{title} has a validation pattern that is too complex"));',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/conversation_view/elicitation.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "{title} is too long to validate safely",
                "{title} has a validation pattern that is too complex",
            },
        )

    def test_extracts_indirect_sandbox_path_captions(self) -> None:
        source = "\n".join(
            [
                "fn render() {",
                '    captioned_path("Source".into(), requested_display, cx);',
                '    captioned_path("Target".into(), granted_display, cx);',
                '    captioned_path("Write Path".into(), requested_display, cx);',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/agent_ui/src/conversation_view/thread_view.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Source", "Target", "Write Path"},
        )

    def test_extracts_indirect_git_restore_prompt_parts(self) -> None:
        source = "\n".join(
            [
                "fn prompt(entry: Entry) {",
                "    maybe!({",
                "    let (message, confirm_text) = if entry.status.is_deleted() {",
                '        ("Are you sure you want to restore ", "Restore File")',
                "    } else {",
                "        (",
                '            "Are you sure you want to discard changes to ",',
                '            "Discard Changes",',
                "        )",
                "    };",
                "    window.prompt(",
                "        &format!(",
                '            "{}{}?",',
                "            message,",
                "            path,",
                "        ),",
                '        &[confirm_text, "Cancel"],',
                "    );",
                "    });",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui/src/git_panel.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Are you sure you want to restore ",
                "Restore File",
                "Are you sure you want to discard changes to ",
                "Discard Changes",
                "{}{}?",
                "Cancel",
            },
        )

    def test_extracts_project_panel_undo_error_notifications(self) -> None:
        source = "\n".join(
            [
                "fn show_error() {",
                '    let title = if undo { "Undo Failed" } else { "Redo Failed" };',
                '    let operation = if is_rename { "rename" } else { "move" };',
                '    format!("Failed to {operation} `{from_name}`. It no longer exists.");',
                '    format!("Failed to {operation} `{from_name}` to `{to_name}`. A file or folder already exists there.");',
                '    format!("Failed to trash `{name}`. It no longer exists.");',
                '    format!("Failed to trash `{name}`.");',
                '    let name = path.file_name().unwrap_or("item");',
                '    format!("Failed to restore `{name}`. Something already exists at its original location.");',
                '    format!("Failed to restore `{name}`. It may have been permanently deleted.");',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/project_panel/src/undo.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Undo Failed",
                "Redo Failed",
                "rename",
                "move",
                "Failed to {operation} `{from_name}`. It no longer exists.",
                "Failed to {operation} `{from_name}` to `{to_name}`. A file or folder already exists there.",
                "Failed to trash `{name}`. It no longer exists.",
                "Failed to trash `{name}`.",
                "item",
                "Failed to restore `{name}`. Something already exists at its original location.",
                "Failed to restore `{name}`. It may have been permanently deleted.",
            },
        )

    def test_extracts_tabular_data_filter_header_stored_in_list_entry(self) -> None:
        source = "\n".join(
            [
                "fn build_entries() {",
                "    entries.push(ColumnFilterListEntry::Header(",
                '        "Hidden by other filters".into(),',
                "    ));",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/tabular_data_preview/src/renderer/table_header.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Hidden by other filters"},
        )

    def test_extracts_git_panel_stash_error_action_fragments(self) -> None:
        source = "\n".join(
            [
                "impl StashKind {",
                "    fn error_action(self) -> &'static str {",
                "        match self {",
                '            StashKind::All => "stash",',
                '            StashKind::Tracked => "stash tracked",',
                '            StashKind::Staged => "stash staged",',
                "        }",
                "    }",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/git_ui/src/git_panel.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"stash", "stash tracked", "stash staged"})
        self.assertTrue(
            all(item.call == "StashKind.error_action" for item in by_source.values())
        )
        self.assertTrue(
            all(item.kind == "status_toast_fragment" for item in by_source.values())
        )

    def test_extracts_default_base_keymap_option(self) -> None:
        source = "\n".join(
            [
                "const OPTIONS: &'static [(&'static str, BaseKeymap)] = &[",
                '    ("Zed (Default)", BaseKeymap::Zed),',
                "];",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/settings/src/base_keymap_setting.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Zed (Default)"},
        )

    def test_extracts_call_diagnostic_helper_labels(self) -> None:
        source = "\n".join(
            [
                "fn labels() {",
                '    let quality = ["Excellent", "Good", "Poor", "Lost"];',
                '    let rating = ["Normal", "High", "Poor"];',
                '    let repair_event_label = if count == 1 { "event" } else { "events" };',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/collab_ui/src/call_stats_modal.rs",
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {"Excellent", "Good", "Poor", "Lost", "Normal", "High", "event", "events"},
        )

    def test_extracts_terminal_sandbox_user_facing_errors(self) -> None:
        direct_source = "\n".join(
            [
                "fn run(error: Error) {",
                '    ToolResult::text_err("Could not select a Linux Zed release for WSL sandboxing");',
                '    ToolResult::text_err(format!("Command cancelled: the user declined to run a command whose sandbox writes to a Windows drive ({error})."));',
                '    ToolResult::text_err(format!("Cannot create a sandbox for this command: {}", error));',
                "}",
            ]
        )
        policy_source = "\n".join(
            [
                "fn to_policy(path: &Path) {",
                '    anyhow::anyhow!("cannot capture writable sandbox path `{}`", path);',
                '    anyhow::anyhow!("cannot re-verify approved sandbox write grant `{}` (if the directory was removed, remove the grant or recreate the directory)", path);',
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            direct_source,
            relative_path="crates/agent/src/tools/terminal_tool.rs",
        )
        occurrences.extend(
            extract_ui_strings_from_source(
                policy_source,
                relative_path="crates/acp_thread/src/terminal.rs",
            )
        )

        self.assertEqual(
            {occurrence.source for occurrence in occurrences},
            {
                "Could not select a Linux Zed release for WSL sandboxing",
                "Command cancelled: the user declined to run a command whose sandbox writes to a Windows drive ({error}).",
                "Cannot create a sandbox for this command: {}",
                "cannot capture writable sandbox path `{}`",
                "cannot re-verify approved sandbox write grant `{}` (if the directory was removed, remove the grant or recreate the directory)",
            },
        )

    def test_extracts_tabular_data_preview_toggle_entry_entries(self) -> None:
        source = r'''
fn settings_menu(menu: ContextMenu) -> ContextMenu {
    let menu = toggle_entry(
        menu.header("Text Alignment"),
        "Top",
        Some("Choose vertical text alignment within cells"),
        true,
        &view_entity,
        |settings| settings.vertical_alignment = VerticalAlignment::Top,
    );
    toggle_entry(menu, "Center", None, false, &view_entity, |_| {})
}
'''

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/tabular_data_preview/src/renderer/settings.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {
                "Text Alignment",
                "Top",
                "Center",
                "Choose vertical text alignment within cells",
            },
        )
        self.assertEqual(by_source["Top"].call, "toggle_entry")
        self.assertEqual(by_source["Top"].kind, "context_menu_entry")
        self.assertEqual(
            by_source["Choose vertical text alignment within cells"].kind,
            "documentation_aside",
        )

    def test_skips_toggle_entry_outside_tabular_data_preview_settings(self) -> None:
        occurrences = extract_ui_strings_from_source(
            r'fn render() { toggle_entry(menu, "Variable Height", None, true, &view, |_| {}); }',
            relative_path="crates/debugger_ui/src/session/running/variable_list.rs",
        )

        self.assertEqual(occurrences, [])

    def test_resolves_tuple_bindings_bound_by_a_match_expression(self) -> None:
        source = r'''
fn render(&self) -> AnyElement {
    let (icon, tooltip_text) = match self.settings.numbering_type {
        RowIdentifiers::SrcLines => (IconName::Code, "Showing file line numbers."),
        RowIdentifiers::RowNum => (IconName::Hash, "Showing sequential row numbers."),
    };
    IconButton::new("row-identifier-toggle", icon).tooltip(Tooltip::text(tooltip_text))
}
'''

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/tabular_data_preview/src/renderer/row_identifiers.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(
            set(by_source),
            {"Showing file line numbers.", "Showing sequential row numbers."},
        )
        self.assertEqual(by_source["Showing file line numbers."].call, "Tooltip::text")

    def test_extracts_provider_response_message_without_the_error_code(self) -> None:
        source = r'''
fn completion_error() -> LanguageModelCompletionError {
    LanguageModelCompletionError::from_provider_response(
        PROVIDER_NAME,
        None,
        Some("ThrottlingException".to_string()),
        "Bedrock request was throttled".to_string(),
        None,
        ProviderErrorCategory::RateLimit,
    )
}
'''

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/language_models/src/provider/bedrock.rs",
        )

        by_source = {occurrence.source: occurrence for occurrence in occurrences}
        self.assertEqual(set(by_source), {"Bedrock request was throttled"})
        self.assertEqual(
            by_source["Bedrock request was throttled"].kind,
            "provider_model_error",
        )

    def test_allowed_literal_span_is_not_reclaimed_by_a_call_rule(self) -> None:
        source = r'''
fn completion_error(name: &str) -> LanguageModelCompletionError {
    LanguageModelCompletionError::from_provider_response(
        PROVIDER_NAME,
        None,
        None,
        format!(
            "Bedrock Mantle denied this request for {}. Mantle-only models require IAM \
             permissions for the `bedrock-mantle` endpoint (for example via the \
             `AmazonBedrockMantleInferenceAccess` managed policy) in addition to whatever \
             permissions your existing Bedrock credentials already have.",
            name
        ),
        None,
        ProviderErrorCategory::Permission,
    )
}
'''

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/language_models/src/provider/bedrock.rs",
        )

        self.assertEqual(len(occurrences), 1)
        self.assertEqual(occurrences[0].call, "BedrockMantle.user_error")
        self.assertEqual(
            occurrences[0].source,
            "Bedrock Mantle denied this request for {}. Mantle-only models require IAM "
            "permissions for the `bedrock-mantle` endpoint (for example via the "
            "`AmazonBedrockMantleInferenceAccess` managed policy) in addition to whatever "
            "permissions your existing Bedrock credentials already have.",
        )

    def test_repository_extract_fails_when_required_composite_rule_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_path = root / "crates" / "example" / "src" / "lib.rs"
            source_path.parent.mkdir(parents=True)
            source_path.write_text('fn render() { Label::new("Visible"); }', encoding="utf-8")

            with self.assertRaisesRegex(
                ValueError,
                "required composite message rules not found: agent.project_rules_count",
            ):
                extract_repository(root)

    def test_repository_extract_merges_explicit_runtime_overlay_messages_as_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            zed_root = root / "zed"
            upstream = zed_root / "crates" / "example" / "src" / "lib.rs"
            upstream.parent.mkdir(parents=True)
            upstream.write_text('fn render() { Label::new("Restart Zed to apply"); }', encoding="utf-8")
            overlay_root = root / "runtime_overlay"
            overlay = overlay_root / "crates" / "settings_ui" / "src" / "locale_picker.rs"
            overlay.parent.mkdir(parents=True)
            overlay.write_text(
                "\n".join(
                    [
                        "fn render(locale: &str) {",
                        '    Label::new(localization::localized_str!("Restart Zed to apply"));',
                        '    let _ = localization::format_message("System Default ({locale})", &[]);',
                        "}",
                    ]
                ),
                encoding="utf-8",
            )

            with patch(
                "tools.zed_i18n.extract.required_composite_message_rule_ids",
                return_value=set(),
            ):
                catalog, manifest = extract_repository(zed_root, overlay_root)

        self.assertEqual(
            set(catalog),
            {"Restart Zed to apply", "System Default ({locale})"},
        )
        self.assertEqual(manifest["Restart Zed to apply"]["status"], "accepted")
        occurrences = manifest["Restart Zed to apply"]["occurrences"]
        self.assertEqual(len(occurrences), 2)
        overlay_occurrence = next(
            occurrence
            for occurrence in occurrences
            if occurrence["file"].startswith("runtime-overlay/")
        )
        self.assertEqual(
            overlay_occurrence["file"],
            "runtime-overlay/crates/settings_ui/src/locale_picker.rs",
        )
        self.assertEqual(overlay_occurrence["call"], "localization::localized_str!")
        self.assertEqual(overlay_occurrence["kind"], "runtime_overlay_message")
        self.assertEqual(manifest["System Default ({locale})"]["status"], "accepted")

    def test_repository_extract_rejects_overlay_ui_literals_without_localization_macro(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            zed_root = root / "zed"
            (zed_root / "crates").mkdir(parents=True)
            overlay_root = root / "runtime_overlay"
            overlay = overlay_root / "crates" / "settings_ui" / "src" / "locale_picker.rs"
            overlay.parent.mkdir(parents=True)
            overlay.write_text('fn render() { Label::new("Unlocalized overlay text"); }', encoding="utf-8")

            with (
                patch(
                    "tools.zed_i18n.extract.required_composite_message_rule_ids",
                    return_value=set(),
                ),
                self.assertRaisesRegex(ValueError, "runtime overlay UI literal is not localized"),
            ):
                extract_repository(zed_root, overlay_root)

    def test_repository_extract_rejects_non_literal_overlay_macro_argument(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            zed_root = root / "zed"
            (zed_root / "crates").mkdir(parents=True)
            overlay_root = root / "runtime_overlay"
            overlay = overlay_root / "crates" / "zed" / "src" / "localization.rs"
            overlay.parent.mkdir(parents=True)
            overlay.write_text(
                "fn render(source: &'static str) { localization::localized_str!(source); }",
                encoding="utf-8",
            )

            with (
                patch(
                    "tools.zed_i18n.extract.required_composite_message_rule_ids",
                    return_value=set(),
                ),
                self.assertRaisesRegex(ValueError, "requires a string literal"),
            ):
                extract_repository(zed_root, overlay_root)

    def test_call_rule_literals_fold_line_continuations_like_rustc(self) -> None:
        source = "\n".join(
            [
                "fn render() {",
                "    Label::new(",
                '        "Alternatively, you can connect to an Ollama server by specifying its \\',
                '                URL and API key (may not be required):",',
                "    );",
                "}",
            ]
        )

        occurrences = extract_ui_strings_from_source(
            source,
            relative_path="crates/example/src/lib.rs",
        )

        self.assertEqual(
            [occurrence.source for occurrence in occurrences],
            [
                "Alternatively, you can connect to an Ollama server by specifying its "
                "URL and API key (may not be required):"
            ],
        )


if __name__ == "__main__":
    unittest.main()
