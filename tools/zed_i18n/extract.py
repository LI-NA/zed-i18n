from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
import re

from .composite_messages import (
    find_composite_message_matches,
    required_composite_message_rule_ids,
)
from .config import GPUI_ACTION_DOCS
from .rust_ast import (
    iter_rust_files as _rust_files,
    make_rust_parser as _rust_parser,
    node_text as _node_text,
    walk_nodes as _walk,
)
from .rust_strings import parse_rust_string_literal


@dataclass(frozen=True)
class StringOccurrence:
    source: str
    file: str
    line: int
    call: str
    kind: str
    start_byte: int
    end_byte: int
    composite_rule_id: str | None = None
    translation_note: str | None = None

    def to_manifest_occurrence(self) -> dict[str, object]:
        data = asdict(self)
        data.pop("source")
        return {key: value for key, value in data.items() if value is not None}


@dataclass(frozen=True)
class LinePattern:
    pattern: re.Pattern[str]
    call: str
    kind: str
    value_group: int
    rust_literal: bool = True


RUST_STRING_LITERAL_PATTERN = re.compile(r'"(?:\\.|[^"\\])*"')


CALL_RULES: dict[str, tuple[int, str, str]] = {
    "MenuItem::action": (0, "menu_item", "MenuItem::action"),
    "Menu::new": (0, "menu", "Menu::new"),
    "ContextMenuEntry::new": (0, "context_menu_entry", "ContextMenuEntry::new"),
    "ConfiguredApiCard::new": (1, "configured_api_card_label", "ConfiguredApiCard::new"),
    "DropdownMenu::new": (1, "dropdown_label", "DropdownMenu::new"),
    "Label::new": (0, "label", "Label::new"),
    "Headline::new": (0, "headline", "Headline::new"),
    "Button::new": (1, "button", "Button::new"),
    "ButtonLink::new": (0, "button_link", "ButtonLink::new"),
    "QuickActionBarButton::new": (5, "tooltip", "QuickActionBarButton::new"),
    "InputField::new": (2, "placeholder", "InputField::new"),
    "Tooltip::text": (0, "tooltip", "Tooltip::text"),
    "Tooltip::simple": (0, "tooltip", "Tooltip::simple"),
    "Tooltip::new": (0, "tooltip", "Tooltip::new"),
    "Toast::new": (1, "toast", "Toast::new"),
    "StatusToast::new": (0, "status_toast", "StatusToast::new"),
    "Notification::new": (0, "notification", "Notification::new"),
    "MessageNotification::new": (0, "notification", "MessageNotification::new"),
    "ErrorMessagePrompt::new": (0, "error_prompt", "ErrorMessagePrompt::new"),
    "LoadingLabel::new": (0, "loading_label", "LoadingLabel::new"),
    "input_output_header": (0, "label", "input_output_header"),
    "copilot_toast": (0, "toast", "copilot_toast"),
    "SharedString::from": (0, "shared_string", "SharedString::from"),
    "SharedString::new": (0, "shared_string", "SharedString::new"),
    "SharedString::new_static": (0, "shared_string", "SharedString::new_static"),
    "SectionHeader::new": (0, "section_header", "SectionHeader::new"),
    "ProjectPickerEntry::Header": (0, "project_picker_header", "ProjectPickerEntry::Header"),
    "SettingsSectionHeader::new": (0, "settings_section_header", "SettingsSectionHeader::new"),
    "SettingsPageItem::SectionHeader": (
        0,
        "settings_section_header",
        "SettingsPageItem::SectionHeader",
    ),
    "ListBulletItem::new": (0, "list_bullet_item", "ListBulletItem::new"),
    "ProfileModalHeader::new": (0, "modal_header", "ProfileModalHeader::new"),
    "ProjectEmptyState::new": (
        0,
        "project_empty_state_label",
        "ProjectEmptyState::new",
    ),
    "render_mermaid_tab_button": (0, "tab_title", "render_mermaid_tab_button"),
    "with_copy_on_right_click": (2, "tooltip", "with_copy_on_right_click"),
}

STRUCT_FIELD_RULES: dict[tuple[str, str], tuple[str, str]] = {
    ("AnnouncementContent", "description"): (
        "announcement_description",
        "announcement_description",
    ),
    ("PendingBindingRow", "action_name"): ("label", "PendingBindingRow.action_name"),
    ("ActionLink", "title"): ("settings_action_title", "ActionLink.title"),
    ("ActionLink", "description"): ("settings_action_description", "ActionLink.description"),
    ("ActionLink", "button_text"): ("settings_action_button", "ActionLink.button_text"),
    ("acp_thread::RetryStatus", "last_error"): ("retry_status_error", "RetryStatus.last_error"),
    ("RetryStatus", "last_error"): ("retry_status_error", "RetryStatus.last_error"),
    ("SettingsPage", "title"): ("settings_page_title", "SettingsPage.title"),
    ("SubPageLink", "title"): ("settings_subpage_title", "SubPageLink.title"),
    ("SubPageLink", "description"): ("settings_subpage_description", "SubPageLink.description"),
    ("SettingItem", "title"): ("setting_title", "SettingItem.title"),
    ("SettingItem", "description"): ("setting_description", "SettingItem.description"),
    ("SettingsFieldMetadata", "placeholder"): (
        "setting_placeholder",
        "SettingsFieldMetadata.placeholder",
    ),
    ("PathPromptOptions", "prompt"): ("path_prompt", "PathPromptOptions.prompt"),
    ("Content", "message"): ("content_message", "Content.message"),
    ("Content", "tooltip_message"): ("tooltip", "Content.tooltip_message"),
    ("FastModeConfirmation", "title"): (
        "fast_mode_confirmation_title",
        "FastModeConfirmation.title",
    ),
    ("FastModeConfirmation", "message"): (
        "fast_mode_confirmation_message",
        "FastModeConfirmation.message",
    ),
    ("SkillLoadError", "message"): ("skill_load_error", "SkillLoadError.message"),
    ("RegistryCard", "warning"): ("label", "RegistryCard.warning"),
    ("LanguageAdditionSuggestion", "title"): ("notification_title", "LanguageAdditionSuggestion.title"),
    ("LanguageAdditionSuggestion", "description"): ("notification", "LanguageAdditionSuggestion.description"),
    ("LanguageAdditionSuggestion", "install_message"): (
        "notification_message",
        "LanguageAdditionSuggestion.install_message",
    ),
}

UI_RETURN_METHODS: dict[str, tuple[str, str]] = {
    "icon_tooltip": ("panel_tooltip", "icon_tooltip"),
    "loading_message": ("status_message", "loading_message"),
    "placeholder_text": ("placeholder", "placeholder_text"),
    "no_matches_text": ("empty_state", "no_matches_text"),
    "tab_content_text": ("tab_title", "tab_content_text"),
}

EXCLUDED_PARTS = {
    "tests",
    "fixtures",
    "examples",
}

TIME_FORMAT_SOURCES = {
    "Today",
    "Yesterday",
    "Today at {}",
    "Yesterday at {}",
    "Just now",
    "1 minute ago",
    "{} minutes ago",
    "1 hour ago",
    "{} hours ago",
    "{} days ago",
    "1 week ago",
    "{} weeks ago",
    "1 month ago",
    "{} months ago",
    "1 year ago",
    "{years} years ago",
    "year",
    "years",
    "month",
    "months",
    "{years} {year_unit} ago",
    "{years} {year_unit}, {months} {month_unit} ago",
}

SANDBOX_APPROVAL_TITLE_SOURCES = {
    "Allow this command to run outside the sandbox?",
    "arbitrary network access",
    "network access",
    "network access to {single}",
    "network access to {first} and {second}",
    "network access to {}, and {last}",
    "unrestricted filesystem writes",
    "write access to {}",
    "Allow this command extra permissions?",
    "Allow {only}?",
    "Allow {first} and {second}?",
    "Allow {}?",
}

SANDBOX_WRITE_PATH_SUMMARY_SOURCES = {
    "0 paths",
    "{} paths",
}

GIT_GRAPH_TIMESTAMP_FALLBACK_SOURCES = {
    "Unknown",
}

TERMINAL_TOOL_DENIAL_OUTPUT_SOURCES = {
    "Command cancelled: user denied permission to run outside the sandbox ({error}).",
    "Command cancelled: user denied the requested sandbox permissions ({error}).",
    "Could not select a Linux Zed release for WSL sandboxing",
    "Command cancelled: the user declined to run a command whose sandbox writes to a Windows drive ({error}).",
    "Cannot create a sandbox for this command: {}",
}

ACP_THREAD_SANDBOX_POLICY_ERROR_SOURCES = {
    "cannot capture writable sandbox path `{}`",
    "cannot re-verify approved sandbox write grant `{}` (if the directory was removed, remove the grant or recreate the directory)",
}

AGENT_THREAD_TOOL_ERROR_SOURCES = {
    "Resuming subagent sessions is not supported",
    "Creating sibling threads is not supported in this environment",
    "Listing available agents is not supported in this environment",
    "Permission to run tool denied by user",
}

SUBAGENT_ERROR_SOURCES = {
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

SUBAGENT_RESUME_ERROR_SOURCES = {
    "model cannot be changed when resuming a subagent session",
}

AGENT_COMPACTION_ERROR_SOURCES = {
    "Automatic context compaction failed",
}

AGENT_THREAD_PERMISSION_LABEL_SOURCES = {
    "Allow for this thread",
    "Allow for this subagent",
    "Run without sandbox for this thread",
    "Run without sandbox for this subagent",
    "Run without sandbox once",
    "Always run without sandbox",
}

AGENT_THREAD_ERROR_CALLOUT_SOURCES = {
    "No credentials are configured for {provider}.",
    "Could not authenticate with {provider}.",
    "{provider} rejected the request due to insufficient permissions.",
}

AGENT_THREAD_SANDBOX_NOTICE_SOURCES = {
    "Ran without sandbox",
    "Unsandboxed execution is enabled in settings.",
    "Unsandboxed execution is allowed for the rest of this thread.",
}

PROMPT_LOCAL_COMMAND_LABEL_SOURCES = {
    "Positive Feedback",
    "Negative Feedback",
}

PROMPT_LOCAL_COMMAND_DESCRIPTION_SOURCES = {
    "Rate this response as helpful. Sends the current conversation to the Zed team.",
    "Rate this response as not helpful. Sends the current conversation to the Zed team.",
}

COMPLETION_GROUP_LABEL_SOURCES = {
    "Actions",
}

AGENT_THREAD_MODEL_NOT_AVAILABLE_TITLE_SOURCES = {
    "Failed to authenticate with {} provider",
    "Model {} was not found",
    "Provider {} was not found",
    "No model selected",
}

AGENT_THREAD_MODEL_NOT_AVAILABLE_DESCRIPTION_SOURCES = {
    "Open the settings to configure the selected provider",
    "You may need to reconfigure authentication for this provider",
    "Open the settings to configure providers",
    "Choose a different model or configure other providers to get started",
    "Configure a provider to get started",
}

AGENT_SKILL_SHARE_LINK_ERROR_SOURCES = {
    "skill share link is not a valid URL",
    "not a skill share link",
    "skill share link is missing the `data` parameter",
    "skill share link `data` is not valid base64",
    "shared skill exceeds the maximum size of {MAX_SKILL_FILE_SIZE} bytes",
    "skill share link `data` is not valid UTF-8",
}

AGENT_PANEL_TOOL_ERROR_SOURCES = {
    "Unknown agent id {id:?}. Call `list_agents_and_models` to see the agents available for `create_thread`.",
    "Source workspace is no longer available",
    "failed to create worktree workspace",
    "new workspace did not register an agent panel",
    "Agent panel is no longer available",
}

AGENT_PANEL_TOOL_WARNING_SOURCES = {
    "The project contained multiple worktrees backed by the same git repository, so they were consolidated into a single new worktree. The new thread's worktree is based on one of them and may not reflect the exact state of the others.",
}

SKILL_CREATOR_ERROR_SOURCES = {
    "Body is required.",
    "Couldn't read shared skill: {err}",
    "SKILL.md file exceeds maximum size of {}KB",
    "GitHub response was not valid UTF-8",
    "failed to fetch {raw_url}",
    "GitHub returned an unexpected redirect ({}) for the authenticated request to {raw_url}",
    "failed to read response body",
    "GitHub returned 404 while fetching the skill; no repository exists at this URL, or it is private",
    "GitHub returned {} while fetching the skill",
    "Enter a valid GitHub URL",
    "GitHub skill URLs must use https://",
    "Paste a GitHub .md URL",
    "Paste a GitHub blob URL that points to a .md file",
    "Paste a GitHub URL that points to a .md file",
    'A skill named "{name}" already exists at {}. Pick a different name.',
    "A file (not a skill directory) already exists at {}. Delete it or pick a different skill name.",
    "failed to check whether {} already exists",
    "failed to create skill directory {}",
    "failed to write {}",
    "failed to serialize skill frontmatter as YAML",
}

ADD_LLM_PROVIDER_VALIDATION_ERROR_SOURCES = {
    "Provider Name cannot be empty",
    "Provider Name is already taken by another provider",
    "API URL cannot be empty",
    "API Key cannot be empty",
    "Model Names must be unique",
    "Model Name cannot be empty",
    "{name} must be a number",
}

CONFIGURE_CONTEXT_SERVER_MODAL_DESCRIPTION_SOURCES = {
    "Check the server docs for required arguments and environment variables.",
}

CONFIGURE_CONTEXT_SERVER_MODAL_TAB_SOURCES = {
    "Local",
    "Remote",
}

CONFIGURE_CONTEXT_SERVER_MODAL_ERROR_SOURCES = {
    "Expected object",
    "Expected exactly one key-value pair",
    "Expected exactly one context server configuration",
    "Context server stopped running",
    "Context server store was dropped",
    "Timed out waiting for context server `{}` to start. Check the Zed log for details.",
}

AGENT_THREAD_IMPORT_STATUS_SOURCES = {
    "Fetching Sessions…",
    "Importing threads from this agent is not possible as it doesn't support ACP's session/list capability.",
    "Failed to fetch sessions: {error}",
    "Could not find workspace to import from.",
    "Did not find any workspaces to import from.",
    "Failed to list sessions.",
}

RATE_PREDICTION_STATUS_LABEL_SOURCES = {
    "Rated Prediction",
    "No Edits Produced",
    "Edits Available",
}

RATE_PREDICTION_TRIGGER_LABEL_SOURCES = {
    "Testing",
    "Diagnostics",
    "Diagnostic Navigation",
    "CLI",
    "Explicit",
    "Buffer Edit",
    "LSP Completion Accepted",
    "Prediction Accepted",
    "Prediction Partially Accepted",
    "Editor Created",
    "Provider Changed",
    "User Info Changed",
    "Vim Mode Changed",
    "Settings Changed",
    "Other",
}

RATE_PREDICTION_VIEW_TAB_SOURCES = {
    "Suggested Edits",
    "Recorded Events & Input",
}

RATE_PREDICTION_INLAY_HINT_SOURCES = {
    "╭─ editable region start\n",
    "\n╰─ editable region end",
}

RATE_PREDICTION_MARKDOWN_SECTION_SOURCES = {
    "## Events\n\n",
    "## Related files\n\n",
    "## Cursor Excerpt\n\n",
}

WORKSPACE_ERROR_ACTION_SOURCES = {
    "Dismiss",
    "See docs",
}

SETTINGS_FORM_VALIDATION_SOURCES = {
    "Agent name is required.",
    "Server name is required.",
    "Command is required.",
    "URL is required.",
    "Invalid URL: {error}",
    "Invalid URL in settings.",
    "Timeout must be a positive whole number of seconds.",
    'An agent named "{}" already exists.',
    'A server named "{}" already exists.',
    'Duplicate {label} "{key}".',
}

SANDBOX_SETTINGS_DESCRIPTION_SOURCES = {
    "Customize how the sandbox for the agents tool should behave.",
    "Each entry is an exact domain (github.com) or a leading-*. subdomain wildcard (*.npmjs.org). IP addresses and local domains are not allowed.",
    "Each entry must be an absolute path and grants write access to the whole subtree.",
    "Each entry must be an absolute path and grants write access to the whole subtree, except protected Git metadata.",
}

SANDBOX_SETTINGS_VALIDATION_SOURCES = {
    "Domain cannot be empty.",
    "IP addresses and local domains aren't allowed; enter a domain like github.com.",
    "Wildcards are only allowed as a leading label, e.g. *.github.com.",
    "Not a valid domain. Use a domain like github.com or *.npmjs.org.",
}

AGENT_THREAD_SANDBOX_STATUS_SOURCES = {
    "From your settings",
    "Allowed in this thread",
    "Write access",
    "Network access",
    "Git metadata access",
    "All paths (unrestricted)",
    "All domains (unrestricted)",
}

SEARCH_PLACEHOLDER_SOURCES = {
    "Replace in project…",
    "Include: e.g. src/**/*.rs",
    "Exclude: e.g. vendor/*, *.lock",
}

FILE_FINDER_PICKER_ACTION_SOURCES = {
    "Create file ",
    "Split…",
    "Left",
    "Right",
    "Up",
    "Down",
    "Open File",
}

TEXT_FINDER_PICKER_ACTION_SOURCES = {
    "Split…",
    "Left",
    "Right",
    "Up",
    "Down",
    "Open File",
    "Open Multiple",
    "Open as Tab",
}

TERMINAL_TRUNCATION_TOOLTIP_SOURCES = {
    "Output exceeded terminal max lines and was truncated, the model received the first {}.",
    "Output is {} long, and to avoid unexpected token usage, only {} was sent back to the agent.",
    "Output was truncated",
}

GIT_COMMIT_CONTEXT_HEADER_SOURCES = {
    "Ref {ref_name}",
    "Commit {sha_short}",
}

GIT_BRANCH_FILTER_LABEL_SOURCES = {
    "All Branches",
    "Local Branches",
    "Remote Branches",
}

DIAGNOSTICS_ARIA_LABEL_SOURCES = {
    "{errors} error{}",
    "{warnings} warning{}",
}

SKILL_DELETE_PROMPT_FRAGMENT_SOURCES = {
    "global",
    "project",
    "used in this project",
    "on this machine",
    "on the remote machine",
}

WORKSPACE_DOCK_ARIA_LABEL_SOURCES = {
    "Left dock",
    "Right dock",
    "Bottom dock",
}

ASKPASS_PROMPT_SOURCES = {
    "Enter passphrase for your Git signing key:",
}

PICKER_PREVIEW_MESSAGE_SOURCES = {
    "No results to preview",
}

REMOTE_SERVER_ACTION_SOURCES = {
    "Connect SSH Server",
    "Connect Dev Container",
    "Add WSL Distro",
    "Open Folder",
    "View Server Options",
}

EDITOR_BREAKPOINT_PLACEHOLDER_SOURCES = {
    "Message to log when a breakpoint is hit. Expressions within {} are interpolated.",
    "Condition when a breakpoint is hit. Expressions within {} are interpolated.",
    "How many breakpoint hits to ignore",
}

EDITOR_BOOKMARK_PLACEHOLDER_SOURCES = {
    "Enter bookmark label (Optional)",
}

WORKSPACE_SECURITY_TRUST_ERROR_SOURCES = {
    "Enter a folder to trust",
    "Enter an absolute folder path",
    "Must be a parent folder of the project",
}

LANGUAGE_MODEL_PROVIDER_MODEL_ERROR_SOURCES = {
    "Failed to fetch model from API: {error}",
}

LANGUAGE_MODEL_PROVIDER_INLINE_TITLE_SOURCES = {
    "Configure ChatGPT",
    "Configure SuperGrok",
}

DELTA_PLAN_DESCRIPTION = "Your organization is on a Delta plan. Create a new organization to subscribe to Zed."

LANGUAGE_MODEL_PROVIDER_INLINE_DESCRIPTION_SOURCES = {
    DELTA_PLAN_DESCRIPTION,
    "Sign in with your ChatGPT Plus or Pro subscription to use OpenAI models in Zed's agent.",
    "Sign in with your SuperGrok subscription to use Grok models in Zed's agent.",
    "Sign in to have access to Zed's complete agentic experience with hosted models.",
    "You have access to Zed's hosted models through your Pro subscription.",
    "Your Pro trial includes $5 of GPT Luna and unlimited edit predictions for 14 days from trial start.",
    "Your Student subscription includes hosted AI access to GPT Luna.",
    "You have access to Zed's hosted models through your organization.",
    "Zed's hosted models are disabled by your organization's configuration.",
    "You have access to Zed's hosted models through your VIP subscription.",
    "Start a free trial with $5 of GPT Luna and unlimited edit predictions for 14 days from trial start.",
    "Subscribe for access to Zed's hosted models.",
}

CONTEXT_SERVER_401_ERROR_SOURCES = {
    "Server returned 401 Unauthorized. Check your configured Authorization header.",
    "Server returned 401 Unauthorized on a non-HTTP transport",
}

COPILOT_WINDOW_TITLE_SOURCES = {
    "Use GitHub Copilot in Zed",
}

BEDROCK_MANTLE_USER_ERROR_SOURCES = {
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

X_AI_SUBSCRIBED_USER_ERROR_SOURCES = {
    (
        "Login succeeded, but this Grok account cannot use the API (HTTP 403). Some plans "
        "do not include this access. You can also use the separate xAI provider with an "
        "API key from console.x.ai."
    ),
}

AGENT_TOOL_CALL_ICON_TOOLTIP_FORMAT_SOURCES = {
    "Interrupted Edit\nTool: {name}",
    "Tool: {name}",
}

AGENT_TOOL_CALL_ICON_TOOLTIP_SOURCES = {
    "Interrupted Edit",
}

SUBSCRIPTION_AUTH_ERROR_PATHS = {
    "crates/openai_subscribed/src/openai_subscribed.rs",
    "crates/x_ai_subscribed/src/x_ai_subscribed.rs",
}

SUBSCRIPTION_AUTH_ERROR_SOURCES = {
    "Failed to save credentials. Please try again.",
    "Sign-in failed. Please try again.",
    "Your session has expired. Please sign in again.",
    "Your SuperGrok session has expired. Sign in again.",
}

ACP_THREAD_UNSUPPORTED_IMAGE_SOURCES = {
    "Image content could not be displayed.",
}

ACP_THREAD_UNSUPPORTED_CONTENT_SOURCES = {
    "Audio content is not supported.",
    "This content is not supported.",
}

ACP_THREAD_MISSING_TOOL_CALL_SOURCES = {
    "Tool call not found",
}

ACP_THREAD_TOOL_CALL_FALLBACK_SOURCES = {
    "Tool call",
}

PICKER_DELEGATE_PLACEHOLDER_SOURCES = {
    "Select the process you want to attach the debugger to",
    "Select a running process to attach to...",
    "Find a task, or run a command in the central pane",
    "Find a task, or run a command",
    "Find a task or type to create a new one...",
    "Find a debug configuration or type to create a new one...",
}

GIT_BRANCH_PICKER_PROMPT_SOURCES = {
    'Branch "{branch_name}" is not fully merged. Force delete it?',
}

PROJECT_PANEL_VALIDATION_SOURCES = {
    "File or directory name cannot be empty.",
    "File or directory name contains leading or trailing whitespace.",
    "File or directory '{}' already exists at location. Please choose a different name.",
}

COLLAB_NOTIFICATION_SOURCES = {
    "{} wants to add you as a contact",
    "{} accepted your contact request",
    "{} invited you to join the #{channel_name} channel",
}

CALL_QUALITY_LABEL_SOURCES = {
    "Excellent",
    "Good",
    "Poor",
    "Lost",
}

CALL_DIAGNOSTIC_LABEL_SOURCES = {
    "Excellent",
    "Good",
    "Poor",
    "Lost",
    "Normal",
    "High",
    "event",
    "events",
}

AGENT_THREAD_SANDBOX_PATH_CAPTION_SOURCES = {
    "Source",
    "Target",
    "Write Path",
}

PROJECT_PANEL_UNDO_ERROR_SOURCES = {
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
}

TABULAR_DATA_FILTER_LIST_HEADER_SOURCES = {
    "Hidden by other filters",
}

ASK_USER_TOOL_ANSWERED_TITLE_SOURCES = {
    "Answered: {selected}",
}

ASK_USER_TOOL_FIELD_TITLE_SOURCES = {
    "Choose an option",
    "Your answer",
    "Or type your own answer",
}

QUICK_ACTION_PREVIEW_TOOLTIP_SOURCES = {
    "Preview Tabular Data",
}

BASE_KEYMAP_OPTION_SOURCES = {
    "Zed (Default)",
}

AGENT_CONFIG_OPTION_SEPARATOR_SOURCES = {
    "Favorites",
    "All Options",
}

LINUX_WSL_SANDBOX_ERROR_SOURCES = {
    "No usable `bwrap` binary was found on your PATH. Install Bubblewrap to let the agent sandbox terminal commands.",
    "The only `bwrap` available is setuid-root, which Zed refuses to run. Install a non-setuid Bubblewrap to let the agent sandbox terminal commands.",
    "`bwrap` is installed but couldn't create a sandbox, likely because unprivileged user namespaces are disabled on this system.",
}

GIT_WORKTREE_PICKER_SECTION_SOURCES = {
    "This Window",
}

GIT_WORKTREE_PICKER_LABEL_SOURCES = {
    'Create "{name}" based on {branch_label}',
}

GIT_WORKTREE_PICKER_PROMPT_SOURCES = {
    'Worktree "{display_name}" contains modified or untracked files. Force delete it?',
}

GIT_WORKTREE_PICKER_DISABLED_REASON_SOURCES = {
    "Cannot create a named worktree in a project with multiple repositories",
    "A worktree with this name already exists",
}

THREADS_ARCHIVE_BUCKET_LABEL_SOURCES = {
    "Today",
    "Yesterday",
    "This Week",
    "Past Week",
    "Older",
}

PROFILE_SELECTOR_DOCUMENTATION_SOURCES = {
    "Get help to write anything.",
    "Chat about your codebase.",
    "Chat about anything with no tools.",
}

GIT_NOTIFY_ERROR_SOURCES = {
    "No active repository",
    "Could not determine default branch",
    "failed to stage file",
    "failed to unstage file",
}

BINARY_FILES_ERROR_SOURCES = {
    "Binary files are not supported",
}

GIT_GRAPH_CHANGED_FILES_COUNT_SOURCES = {
    "{} Changed {}",
}

GIT_GRAPH_CHANGED_FILES_COUNT_FRAGMENT_SOURCES = {
    "File",
    "Files",
}

EMMET_INLINE_UI_SOURCES = {
    "Emmet abbreviation, e.g. ul>li*",
    "No Emmet expansion for {abbreviation:?}",
}

AGENT_SKILL_DESCRIPTION_UI_SOURCES = {
    "Skill description is {actual_len} characters, exceeding the {max_len}-character limit. The skill was loaded, but long descriptions may consume more model-context tokens.",
    "Skill description must be at most {MAX_SKILL_DESCRIPTION_LEN} characters",
}

WATCHER_DEBUG_UI_SOURCES = {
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
}


def should_skip_path(relative_path: str) -> bool:
    normalized = Path(relative_path).as_posix()
    parts = set(normalized.split("/"))
    if parts & EXCLUDED_PARTS:
        return True
    if Path(normalized).name.endswith("_tests.rs"):
        return True
    if normalized.startswith("crates/component_preview/"):
        return True
    if normalized.startswith("crates/ui/src/components/") and "/stories" in normalized:
        return True
    return False


def extract_ui_strings_from_source(source: str, relative_path: str) -> list[StringOccurrence]:
    if should_skip_path(relative_path):
        return []

    source_bytes = source.encode("utf-8")
    parser = _rust_parser()
    tree = parser.parse(source_bytes)
    if tree is None:
        return []

    occurrences: list[StringOccurrence] = []
    allowed_literal_occurrences = _extract_allowed_literal_occurrences(
        source_bytes,
        relative_path,
    )
    occurrences.extend(allowed_literal_occurrences)
    allowed_literal_spans = {
        (occurrence.start_byte, occurrence.end_byte)
        for occurrence in allowed_literal_occurrences
    }
    for node in _walk(tree.root_node):
        if node.type != "call_expression":
            continue
        function_node = node.child_by_field_name("function")
        arguments_node = node.child_by_field_name("arguments")
        if function_node is None or arguments_node is None:
            continue

        call = _node_text(source_bytes, function_node)
        arguments = list(arguments_node.named_children)
        occurrences.extend(
            _extract_git_branch_diff_notification_errors_for_call(
                source_bytes,
                function_node,
                relative_path,
            )
        )
        rules = list(_rules_for_call(call))
        rules.extend(_contextual_rules_for_call(call, relative_path))
        for argument_index, kind, call_name in rules:
            if argument_index >= len(arguments):
                continue
            if kind == "shared_string" and _is_inside_adapter_language_name(source_bytes, node):
                continue

            argument_node = arguments[argument_index]
            platform_modifier = _platform_modifier_concat_occurrence(
                source_bytes,
                argument_node,
                relative_path,
                call_name,
            )
            if platform_modifier is not None:
                occurrences.append(platform_modifier)
                continue
            for literal_node in _visible_literal_nodes(
                source_bytes,
                argument_node,
                allow_unwrap_or=kind == "placeholder",
            ):
                if (
                    literal_node.start_byte,
                    literal_node.end_byte,
                ) in allowed_literal_spans:
                    continue
                literal = _node_text(source_bytes, literal_node)
                parsed_source = parse_rust_string_literal(literal)
                if _should_skip_contextual_call_source(parsed_source, call_name):
                    continue
                occurrences.append(
                    StringOccurrence(
                        source=parsed_source,
                        file=relative_path,
                        line=literal_node.start_point[0] + 1,
                        call=call_name,
                        kind=kind,
                        start_byte=literal_node.start_byte,
                        end_byte=literal_node.end_byte,
                    )
                )

    for node in _walk(tree.root_node):
        if node.type != "field_initializer":
            continue
        occurrence = _extract_struct_field_occurrence(source_bytes, node, relative_path)
        if occurrence is not None:
            occurrences.append(occurrence)

    for node in _walk(tree.root_node):
        if node.type != "function_item":
            continue
        occurrences.extend(_extract_ui_return_method_occurrences(source_bytes, node, relative_path))

    occurrences.extend(_extract_action_doc_comments(source, relative_path))
    if relative_path == "crates/tabular_data_preview/src/tabular_data_preview.rs":
        for item in tree.root_node.named_children:
            if item.type != "enum_item" or item.child_by_field_name("name").text != b"MoveUnit":
                continue
            for child in item.child_by_field_name("body").named_children:
                if child.type == "line_comment":
                    occurrences.extend(_occurrences_for_line_pattern(
                        SCHEMA_DOC_COMMENT_PATTERN, _node_text(source_bytes, child),
                        child.start_byte, child.start_point[0] + 1, relative_path,
                    ))
    occurrences.extend(_extract_line_candidates(source, relative_path))
    occurrences.extend(_extract_agent_dirty_buffer_prompt_occurrences(source_bytes, relative_path))
    occurrences.extend(_extract_agent_permission_option_occurrences(source, relative_path))
    occurrences.extend(_extract_exact_line_literal_occurrences(source, relative_path))
    occurrences.extend(_extract_text_for_keystroke_occurrences(source, relative_path))
    occurrences.extend(_extract_prompt_error_detail_occurrences(source_bytes, relative_path))
    occurrences.extend(_extract_binary_files_error_occurrences(source_bytes, relative_path))
    occurrences.extend(_extract_settings_enum_variant_labels(source, relative_path))
    composite_matches = find_composite_message_matches(source_bytes, relative_path)
    claimed_spans = {
        (match.literal_start_byte, match.literal_end_byte) for match in composite_matches
    }
    occurrences = [
        occurrence
        for occurrence in occurrences
        if (occurrence.start_byte, occurrence.end_byte) not in claimed_spans
    ]
    occurrences.extend(
        StringOccurrence(
            source=match.rule.virtual_source,
            file=relative_path,
            line=match.line,
            call=match.rule.call,
            kind=match.rule.kind,
            start_byte=match.literal_start_byte,
            end_byte=match.literal_end_byte,
            composite_rule_id=match.rule.id,
            translation_note=match.rule.translation_note,
        )
        for match in composite_matches
    )
    return _dedupe_occurrences(occurrences)


def extract_repository(
    zed_root: Path,
    overlay_root: Path | None = None,
) -> tuple[dict[str, str], dict[str, dict[str, object]]]:
    catalog: dict[str, str] = {}
    manifest: dict[str, dict[str, object]] = {}
    matched_composite_rule_ids: set[str] = set()
    for rust_file in _rust_files(zed_root):
        relative_path = rust_file.relative_to(zed_root).as_posix()
        source = rust_file.read_text(encoding="utf-8")
        for occurrence in extract_ui_strings_from_source(source, relative_path):
            if occurrence.composite_rule_id is not None:
                matched_composite_rule_ids.add(occurrence.composite_rule_id)
            _add_repository_occurrence(catalog, manifest, occurrence, accepted=False)
    missing_rule_ids = required_composite_message_rule_ids() - matched_composite_rule_ids
    if missing_rule_ids:
        missing = ", ".join(sorted(missing_rule_ids))
        raise ValueError(f"required composite message rules not found: {missing}")
    if overlay_root is not None and overlay_root.exists():
        # GPUI is a git dependency. Its action docs are still displayed by Zed.
        docs = overlay_root / Path(GPUI_ACTION_DOCS).name
        if docs.is_file():
            offset = 0
            for number, line in enumerate(docs.read_text(encoding="utf-8").splitlines(keepends=True), 1):
                occurrence = _action_doc_comment_for_line(line, offset, number, GPUI_ACTION_DOCS)
                if occurrence is not None:
                    _add_repository_occurrence(catalog, manifest, occurrence, accepted=True)
                offset += len(line.encode("utf-8"))
        for rust_file in sorted(overlay_root.glob("**/*.rs")):
            relative_path = rust_file.relative_to(overlay_root).as_posix()
            manifest_path = f"runtime-overlay/{relative_path}"
            source = rust_file.read_text(encoding="utf-8")
            for occurrence in _extract_runtime_overlay_occurrences(source, manifest_path):
                _add_repository_occurrence(catalog, manifest, occurrence, accepted=True)
    return catalog, manifest


def _add_repository_occurrence(
    catalog: dict[str, str],
    manifest: dict[str, dict[str, object]],
    occurrence: StringOccurrence,
    *,
    accepted: bool,
) -> None:
    catalog.setdefault(occurrence.source, occurrence.source)
    entry = manifest.setdefault(
        occurrence.source,
        {
            "status": "accepted" if accepted else "needs_review",
            "occurrences": [],
        },
    )
    if accepted:
        entry["status"] = "accepted"
    entry["occurrences"].append(occurrence.to_manifest_occurrence())


def _extract_runtime_overlay_occurrences(
    source: str,
    relative_path: str,
) -> list[StringOccurrence]:
    source_bytes = source.encode("utf-8")
    tree = _rust_parser().parse(source_bytes)
    explicit: list[StringOccurrence] = []

    for node in _walk(tree.root_node):
        if node.type == "macro_invocation":
            invocation = _node_text(source_bytes, node)
            macro_name = invocation.split("!", 1)[0].strip()
            if macro_name != "localization::localized_str":
                continue
            literals = [child for child in _walk(node) if child.type == "string_literal"]
            if len(literals) != 1:
                raise ValueError(
                    f"localization::localized_str! requires a string literal: {relative_path}:"
                    f"{node.start_point[0] + 1}"
                )
            literal = literals[0]
            explicit.append(
                _runtime_overlay_occurrence(
                    source_bytes,
                    literal,
                    relative_path,
                    call="localization::localized_str!",
                )
            )
        elif node.type == "call_expression":
            function = node.child_by_field_name("function")
            arguments = node.child_by_field_name("arguments")
            if function is None or arguments is None:
                continue
            if _node_text(source_bytes, function) != "localization::format_message":
                continue
            named_arguments = list(arguments.named_children)
            if not named_arguments or named_arguments[0].type != "string_literal":
                raise ValueError(
                    f"localization::format_message requires a string literal: {relative_path}:"
                    f"{node.start_point[0] + 1}"
                )
            explicit.append(
                _runtime_overlay_occurrence(
                    source_bytes,
                    named_arguments[0],
                    relative_path,
                    call="localization::format_message",
                )
            )

    explicit_spans = {(item.start_byte, item.end_byte) for item in explicit}
    ordinary = [
        occurrence
        for occurrence in extract_ui_strings_from_source(source, relative_path)
        if (occurrence.start_byte, occurrence.end_byte) not in explicit_spans
    ]
    if ordinary:
        first = ordinary[0]
        raise ValueError(
            "runtime overlay UI literal is not localized: "
            f"{relative_path}:{first.line}: {first.source!r}"
        )
    return _dedupe_occurrences(explicit)


def _runtime_overlay_occurrence(
    source_bytes: bytes,
    literal_node,
    relative_path: str,
    *,
    call: str,
) -> StringOccurrence:
    return StringOccurrence(
        source=parse_rust_string_literal(_node_text(source_bytes, literal_node)),
        file=relative_path,
        line=literal_node.start_point[0] + 1,
        call=call,
        kind="runtime_overlay_message",
        start_byte=literal_node.start_byte,
        end_byte=literal_node.end_byte,
    )


def _rules_for_call(call: str) -> tuple[tuple[int, str, str], ...]:
    canonical = _canonical_call(call)
    if canonical in CALL_RULES:
        return (CALL_RULES[canonical],)
    if canonical == "Toast::new" or canonical.endswith("::Toast::new"):
        return ((1, "toast", "Toast::new"),)
    if canonical == "Chip::new" or canonical.endswith("::Chip::new"):
        return ((0, "chip", "Chip::new"),)
    if canonical == "ToggleButtonSimple::new" or canonical.endswith("::ToggleButtonSimple::new"):
        return ((0, "toggle_button", "ToggleButtonSimple::new"),)
    if canonical == "ViewWidth::new" or canonical.endswith("::ViewWidth::new"):
        return ((1, "debugger_memory_width", "ViewWidth::new"),)
    if canonical == "InlineDescription::Text" or canonical.endswith("::InlineDescription::Text"):
        return ((0, "inline_description", "InlineDescription::Text"),)
    if canonical.endswith(".set_placeholder_text") or canonical == "set_placeholder_text":
        return ((0, "placeholder", "set_placeholder_text"),)
    if canonical.endswith(".set_window_title") or canonical == "set_window_title":
        return ((0, "window_title", "set_window_title"),)
    if canonical.endswith(".show_inline_input") or canonical == "show_inline_input":
        return ((0, "placeholder", "show_inline_input"),)
    if canonical.endswith(".with_placeholder") or canonical == "with_placeholder":
        return ((0, "placeholder", "with_placeholder"),)
    if canonical.endswith(".tooltip_label") or canonical == "tooltip_label":
        return ((0, "tooltip", "tooltip_label"),)
    if canonical.endswith(".headline") or canonical == "headline":
        return ((0, "headline", "headline"),)
    if canonical.endswith(".header") and _looks_like_context_menu_header_call(canonical):
        return ((0, "context_menu_header", "header"),)
    if (
        canonical == "submenu_with_colored_icon"
        or canonical.endswith(".submenu_with_colored_icon")
    ):
        return ((0, "context_menu_submenu", "submenu_with_colored_icon"),)
    if canonical.endswith(".button_label") or canonical == "button_label":
        return ((0, "button_label", "button_label"),)
    if canonical.endswith(".tooltip") or canonical == "tooltip":
        return ((0, "tooltip", "tooltip"),)
    if canonical.endswith(".aria_label") or canonical == "aria_label":
        return ((0, "accessibility_label", "aria_label"),)
    if canonical.endswith(".with_title") or canonical == "with_title":
        return ((0, "notification_title", "with_title"),)
    if canonical.endswith(".more_info_message") or canonical == "more_info_message":
        return ((0, "notification_more_info", "more_info_message"),)
    if canonical.endswith(".with_link_button") or canonical == "with_link_button":
        return ((0, "link_button", "with_link_button"),)
    if canonical.endswith("ErrorAction::new") or canonical.endswith("ErrorAction::link"):
        return ((0, "workspace_error_action", "WorkspaceError.action"),)
    if canonical.endswith(".primary_message") or canonical == "primary_message":
        return ((0, "notification_message", "primary_message"),)
    if canonical.endswith(".secondary_message") or canonical == "secondary_message":
        return ((0, "notification_message", "secondary_message"),)
    if canonical.endswith(".secondary_menu_entry") or canonical == "secondary_menu_entry":
        return ((0, "context_menu_entry", "secondary_menu_entry"),)
    if canonical.endswith(".documentation_aside") or canonical == "documentation_aside":
        return ((1, "documentation_aside", "documentation_aside"),)
    if canonical.endswith(".render_section_title") or canonical == "render_section_title":
        return (
            (0, "section_title", "render_section_title"),
            (1, "section_description", "render_section_title"),
        )
    if canonical.endswith(".render_error_callout") or canonical == "render_error_callout":
        return (
            (0, "callout_title", "render_error_callout"),
            (1, "callout_description", "render_error_callout"),
        )
    if canonical.endswith(".render_metric_row") or canonical == "render_metric_row":
        return (
            (0, "metric_title", "render_metric_row"),
            (1, "metric_description", "render_metric_row"),
        )
    if canonical.endswith(".render_loading") or canonical == "render_loading":
        return ((0, "loading_label", "render_loading"),)
    if canonical.endswith(".render_feature_upsell_banner") or canonical == "render_feature_upsell_banner":
        return ((0, "feature_upsell", "render_feature_upsell_banner"),)
    if canonical.endswith("render_local_action_button"):
        return ((3, "tooltip", "render_local_action_button"),)
    if canonical.endswith("render_edit_prediction_end_of_line_popover"):
        return ((0, "edit_prediction_popover", "render_edit_prediction_end_of_line_popover"),)
    if canonical.endswith("render_edit_prediction_line_popover"):
        return ((0, "edit_prediction_popover", "render_edit_prediction_line_popover"),)
    if (
        canonical == "show_deferred_toast"
        or canonical.endswith(".show_deferred_toast")
        or canonical.endswith("::show_deferred_toast")
    ):
        return ((1, "toast", "show_deferred_toast"),)
    if canonical == "show_etw_notification":
        return ((1, "notification", "show_etw_notification"),)
    if canonical == "show_etw_notification_with_action":
        return (
            (1, "notification", "show_etw_notification_with_action"),
            (2, "notification_action", "show_etw_notification_with_action"),
        )
    if canonical.endswith(".on_click") and "Toast::new" in canonical:
        return ((0, "toast_action", "Toast::on_click"),)
    if canonical.endswith(".link") or canonical == "link":
        return ((0, "link", "link"),)
    if canonical.endswith(".link_with_handler") or canonical == "link_with_handler":
        return ((0, "link", "link_with_handler"),)
    if canonical.endswith("Tooltip::with_meta") or canonical.endswith("Tooltip::with_meta_in"):
        return (
            (0, "tooltip", "Tooltip::with_meta"),
            (2, "tooltip_meta", "Tooltip::with_meta"),
        )
    if canonical.endswith("Tooltip::for_action_title") or canonical.endswith(
        "Tooltip::for_action_title_in"
    ):
        return ((0, "tooltip", "Tooltip::for_action_title"),)
    if canonical.endswith("Tooltip::for_action") or canonical.endswith("Tooltip::for_action_in"):
        return ((0, "tooltip", "Tooltip::for_action"),)
    if canonical == "SwitchField::new":
        return (
            (1, "switch_label", "SwitchField::new"),
            (2, "switch_description", "SwitchField::new"),
        )
    if canonical.endswith(".suffix") and "KeybindingHint::" in canonical:
        return ((0, "keybinding_hint_suffix", "KeybindingHint.suffix"),)
    if canonical in {"panel_button", "panel_filled_button"}:
        return ((0, "button", canonical),)
    if canonical == "split_button":
        return ((1, "button", "split_button"),)
    if canonical == "git_action_tooltip":
        return ((0, "tooltip", "git_action_tooltip"),)
    if canonical.endswith(".prompt") or canonical == "prompt":
        return (
            (1, "prompt_message", "prompt"),
            (2, "prompt_detail", "prompt"),
            (3, "prompt_answer", "prompt"),
        )
    if canonical.endswith(".title") and "Callout::new" in canonical:
        return ((0, "callout_title", "title"),)
    if canonical.endswith(".description") and (
        "Callout::new" in canonical or "ModalHeader::new" in canonical
    ):
        return ((0, "description", "description"),)
    if canonical.endswith(".label") or canonical == "label":
        return ((0, "label", "label"),)
    if canonical.endswith(".child") or canonical == "child":
        return ((0, "child_text", "child"),)
    if canonical.endswith(".entry"):
        return ((0, "context_menu_entry", "entry"),)
    if canonical.endswith(".toggleable_entry"):
        return ((0, "context_menu_entry", "toggleable_entry"),)
    if canonical.endswith(".submenu") or canonical.endswith(".submenu_with_icon"):
        return ((0, "context_menu_submenu", "submenu"),)
    if canonical.endswith(".action"):
        return ((0, "context_menu_action", "action"),)
    if canonical.endswith(".action_disabled_when"):
        return ((1, "context_menu_action", "action_disabled_when"),)
    return ()


def _contextual_rules_for_call(call: str, relative_path: str) -> tuple[tuple[int, str, str], ...]:
    canonical = _canonical_call(call)
    if relative_path == "crates/search/src/project_search.rs" and canonical == "render_landing_action_button":
        return ((1, "button", "render_landing_action_button"),)
    if _is_agent_thread_view_path(relative_path) and canonical.endswith(".stop_description"):
        return ((0, "tooltip_meta", "stop_description"),)
    if (
        relative_path == "crates/editor/src/git.rs"
        and _is_method_call(canonical, "show_blame_revision_toast")
    ):
        return ((0, "toast", "show_blame_revision_toast"),)
    if _is_announcement_path(relative_path) and _is_bullet_items_push_call(canonical):
        return ((0, "announcement_bullet", "announcement_bullet"),)
    if _is_skills_illustration_path(relative_path) and canonical == "skill_crease":
        return ((1, "skill_illustration_source", "skill_crease.source"),)
    if _is_agent_conversation_view_path(relative_path) and _is_method_call(
        canonical, "notify_with_sound"
    ):
        return ((0, "notification", "notify_with_sound"),)
    if _is_agent_conversation_view_path(relative_path) and canonical == "self.notify_for_action":
        return ((0, "notification", "notify_for_action"),)
    if _is_settings_ui_root_path(relative_path) and canonical == "banner":
        return (
            (0, "settings_warning_banner", "settings_warning_banner"),
            (1, "settings_warning_detail", "settings_warning_banner"),
        )
    if _is_agent_permission_options_path(relative_path) and canonical.endswith(
        "PermissionOption::new"
    ):
        return ((1, "permission_option", "PermissionOption::new"),)
    if _is_agent_config_options_path(relative_path) and canonical == "action_tooltip_container":
        return ((0, "tooltip", "action_tooltip_container"),)
    if (
        _is_agent_ui_root_path(relative_path)
        and canonical == "show_rules_to_skills_migration_toast"
    ):
        return ((1, "toast", "show_rules_to_skills_migration_toast"),)
    if _is_git_graph_path(relative_path) and canonical.endswith(".header"):
        return ((0, "context_menu_header", "header"),)
    if (
        _is_tabular_data_preview_settings_path(relative_path)
        and canonical == "toggle_entry"
    ):
        return (
            (1, "context_menu_entry", "toggle_entry"),
            (2, "documentation_aside", "toggle_entry.description"),
        )
    if (
        _is_git_diff_multibuffer_caller_path(relative_path)
        and canonical == "DiffMultibuffer::new"
    ):
        return ((2, "empty_state", "DiffMultibuffer::new"),)
    if _is_zed_root_path(relative_path) and canonical == "open_bundled_file":
        return ((2, "bundled_file_title", "open_bundled_file"),)
    if _is_add_llm_provider_modal_path(relative_path) and canonical == "single_line_input":
        return (
            (0, "input_label", "single_line_input"),
            (1, "placeholder", "single_line_input.placeholder"),
        )
    if _is_settings_ui_path(relative_path):
        if canonical.endswith("push_dynamic_sub_page"):
            return (
                (0, "settings_subpage_title", "push_dynamic_sub_page"),
                (1, "settings_subpage_breadcrumb", "push_dynamic_sub_page"),
            )
        if canonical.endswith("render_settings_item_layout"):
            return (
                (1, "setting_title", "render_settings_item_layout"),
                (2, "setting_description", "render_settings_item_layout"),
            )
        if canonical in {"render_form_field", "render_kv_section"}:
            if _is_llm_providers_page_path(relative_path) and canonical == "render_form_field":
                return (
                    (0, "setting_title", canonical),
                    (1, "setting_description", canonical),
                )
            return (
                (1, "setting_title", canonical),
                (2, "setting_description", canonical),
            )
        if _is_llm_providers_page_path(relative_path) and canonical == "render_capability_checkbox":
            return ((2, "setting_checkbox_label", "render_capability_checkbox"),)
        if _is_sandbox_settings_page_path(relative_path) and canonical == "render_list_section":
            return (
                (0, "settings_list_section_title", "render_list_section"),
                (1, "settings_list_section_description", "render_list_section"),
            )
        if canonical == "new_input":
            return ((0, "setting_placeholder", "new_input.placeholder"),)
    if _is_thread_search_bar_path(relative_path) and canonical == "nav_button":
        return ((3, "tooltip", "nav_button"),)
    if _is_agent_thread_view_path(relative_path):
        if _is_method_call(canonical, "show_local_command_toast"):
            return ((0, "status_toast", "show_local_command_toast"),)
        if canonical == "render_sandbox_policy_section":
            return ((0, "sandbox_status_section", "render_sandbox_policy_section"),)
        if canonical == "sandbox_status_group":
            return ((0, "sandbox_status_group", "sandbox_status_group"),)
        if canonical == "sandbox_message_row":
            return ((0, "sandbox_status_message", "sandbox_message_row"),)
    if _is_agent_thread_view_path(relative_path) or _is_sandbox_status_tooltip_path(relative_path):
        if canonical == "SandboxSection::new":
            return ((0, "sandbox_status_section", "SandboxSection::new"),)
        if canonical == "SandboxGroup::new":
            return ((0, "sandbox_status_group", "SandboxGroup::new"),)
        if canonical == "SandboxRow::message":
            return ((0, "sandbox_status_message", "SandboxRow::message"),)
    if _is_remote_servers_path(relative_path) and canonical.endswith("render_action_item"):
        return ((2, "remote_server_action", "render_action_item"),)
    if _is_editor_path(relative_path) and canonical.endswith("add_edit_block"):
        return ((2, "placeholder", "add_edit_block"),)
    if _is_language_model_provider_path(relative_path):
        if canonical.endswith("ApiKeyEditor::new"):
            return ((2, "placeholder", "ApiKeyEditor::new.placeholder"),)
        if canonical.endswith("Model::new_disabled"):
            return ((1, "provider_model_error", "Model::new_disabled"),)
    if canonical.endswith("from_provider_response"):
        return ((3, "provider_model_error", "from_provider_response"),)
    if _is_prompt_error_call(canonical):
        return ((0, "error_prompt", _prompt_error_call_name(canonical)),)
    if _is_method_call(canonical, "show_error") or (
        relative_path == "crates/auto_update_helper/src/auto_update_helper.rs"
        and canonical == "dialog::show_error"
    ):
        return ((0, "error_prompt", "show_error"),)
    if _is_git_panel_path(relative_path) and canonical.endswith(
        "render_history_placeholder"
    ):
        return ((0, "empty_state", "render_history_placeholder"),)
    if _is_git_panel_path(relative_path) and canonical == "error_spawn":
        return ((0, "error_prompt", "error_spawn"),)
    if _is_git_commit_view_path(relative_path) and canonical.endswith("Self::stash_action"):
        return ((1, "prompt_answer", "stash_action"),)
    return ()


def _platform_modifier_concat_occurrence(
    source_bytes: bytes,
    node,
    relative_path: str,
    call_name: str,
) -> StringOccurrence | None:
    if node.type != "macro_invocation":
        return None
    raw = _node_text(source_bytes, node)
    source = _platform_modifier_format_source(raw)
    if source is None:
        return None
    return StringOccurrence(
        source=source,
        file=relative_path,
        line=node.start_point[0] + 1,
        call=call_name,
        kind="platform_modifier_format",
        start_byte=node.start_byte,
        end_byte=node.end_byte,
        translation_note=(
            "The {modifier} placeholder is the platform key name: alt on Windows/Linux "
            "and option on macOS. Preserve the placeholder and place it naturally."
        ),
    )


def _platform_modifier_format_source(raw: str) -> str | None:
    match = re.fullmatch(
        r'concat!\(\s*("(?:\\.|[^"\\])*")\s*,\s*'
        r'ui::alt_key_name!\(\)\s*,\s*("(?:\\.|[^"\\])*")\s*\)',
        raw,
        re.S,
    )
    if match is None:
        return None
    return (
        parse_rust_string_literal(match.group(1))
        + "{modifier}"
        + parse_rust_string_literal(match.group(2))
    )


def _extract_git_branch_diff_notification_errors_for_call(
    source_bytes: bytes,
    function_node,
    relative_path: str,
) -> list[StringOccurrence]:
    if not _is_git_branch_diff_path(relative_path):
        return []

    call = _node_text(source_bytes, function_node)
    if not _is_method_call(call, "detach_and_notify_err"):
        return []

    receiver_node = function_node.child_by_field_name("value")
    if receiver_node is None:
        return []

    occurrences: list[StringOccurrence] = []
    for literal_node in _string_literal_nodes(receiver_node):
        source = parse_rust_string_literal(_node_text(source_bytes, literal_node))
        if source not in GIT_NOTIFY_ERROR_SOURCES:
            continue
        occurrences.append(
            StringOccurrence(
                source=source,
                file=relative_path,
                line=literal_node.start_point[0] + 1,
                call="git_user_error",
                kind="notification_error",
                start_byte=literal_node.start_byte,
                end_byte=literal_node.end_byte,
            )
        )
    return occurrences


def _canonical_call(call: str) -> str:
    return call.strip()


def _is_method_call(call: str, method_name: str) -> bool:
    return call == method_name or call.endswith(f".{method_name}")


def _is_prompt_error_call(call: str) -> bool:
    return _is_method_call(call, "prompt_err") or _is_method_call(call, "detach_and_prompt_err")


def _prompt_error_call_name(call: str) -> str:
    if _is_method_call(call, "detach_and_prompt_err"):
        return "detach_and_prompt_err"
    return "prompt_err"


def _is_inside_adapter_language_name(source_bytes: bytes, node) -> bool:
    # Debug adapter language names are registry identifiers matched against
    # `LanguageName`, never display text; language names stay untranslated.
    current = node.parent
    while current is not None:
        if current.type == "function_item":
            name_node = current.child_by_field_name("name")
            return (
                name_node is not None
                and _node_text(source_bytes, name_node) == "adapter_language_name"
            )
        current = current.parent
    return False


def _should_skip_contextual_call_source(source: str, call_name: str) -> bool:
    if source == "":
        return True
    if call_name in {"single_line_input.placeholder", "new_input.placeholder"} and source.strip().isdigit():
        return True
    return False


def _is_bullet_items_push_call(call: str) -> bool:
    return re.sub(r"\s+", "", call) == "bullet_items.push"


def _looks_like_context_menu_header_call(call: str) -> bool:
    normalized = re.sub(r"\s+", "", call)
    return normalized.startswith("menu.") or ".menu." in normalized


def _extract_struct_field_occurrence(source_bytes: bytes, node, relative_path: str) -> StringOccurrence | None:
    struct_name = _nearest_struct_name(source_bytes, node)
    field_name = _field_name(source_bytes, node)
    if struct_name is None or field_name is None:
        return None
    if struct_name == "Content" and not _is_activity_indicator_path(relative_path):
        return None

    rule = STRUCT_FIELD_RULES.get((struct_name, field_name))
    allowed_sources: set[str] | None = None
    if _is_git_remote_output_path(relative_path) and (struct_name, field_name) == ("PullRequestHint", "label"):
        rule = ("git_remote_link", "PullRequestHint.label")
    if (
        rule is None
        and _is_context_server_store_path(relative_path)
        and struct_name == "ContextServerState::Error"
        and field_name == "error"
    ):
        rule = ("context_server_error", "resolve_auth_required")
        allowed_sources = CONTEXT_SERVER_401_ERROR_SOURCES
    if (
        rule is None
        and _is_agent_completion_provider_path(relative_path)
        and struct_name == "CompletionGroup"
        and field_name == "label"
    ):
        rule = ("completion_group_label", "CompletionGroup.label")
        allowed_sources = COMPLETION_GROUP_LABEL_SOURCES
    if (
        rule is None
        and _is_copilot_sign_in_path(relative_path)
        and struct_name == "gpui::TitlebarOptions"
        and field_name == "title"
    ):
        rule = ("window_title", "TitlebarOptions.title")
        allowed_sources = COPILOT_WINDOW_TITLE_SOURCES
    if rule is None:
        return None

    value_node = node.child_by_field_name("value")
    if value_node is None:
        return None

    literal_node = _first_string_literal(value_node)
    if literal_node is None:
        return None

    literal = _node_text(source_bytes, literal_node)
    source = parse_rust_string_literal(literal)
    if allowed_sources is not None and source not in allowed_sources:
        return None
    kind, call_name = rule
    return StringOccurrence(
        source=source,
        file=relative_path,
        line=literal_node.start_point[0] + 1,
        call=call_name,
        kind=kind,
        start_byte=literal_node.start_byte,
        end_byte=literal_node.end_byte,
    )


def _extract_ui_return_method_occurrences(source_bytes: bytes, node, relative_path: str) -> list[StringOccurrence]:
    name_node = node.child_by_field_name("name")
    body_node = node.child_by_field_name("body")
    if name_node is None or body_node is None:
        return []

    method_name = _node_text(source_bytes, name_node)
    rule = UI_RETURN_METHODS.get(method_name)
    if rule is None and relative_path == "crates/zed/src/watcher_debug.rs":
        if method_name == "label":
            rule = ("tab_title", "WatcherTab.label")
        elif method_name == "description":
            rule = ("description", "WatcherTab.description")
        elif method_name == "empty_message":
            rule = ("empty_state", "WatcherTab.empty_message")
    if rule is None and relative_path == "crates/workspace/src/dock.rs" and method_name == "label":
        rule = ("dock_position_label", "DockPosition.label")
    if (
        rule is None
        and relative_path == "crates/extensions_ui/src/components/extension_card.rs"
        and method_name == "extension_provides_label"
    ):
        rule = ("extension_provides_label", "extension_provides_label")
    if rule is None and _is_agent_tool_path(relative_path) and method_name == "initial_title":
        rule = ("agent_tool_title", "initial_title")
    if rule is None and _is_git_panel_path(relative_path) and method_name == "error_action":
        rule = ("status_toast_fragment", "StashKind.error_action")
    if (
        rule is None
        and relative_path == "crates/agent/src/tools/context_server_registry.rs"
        and method_name == "format_mcp_initial_title"
    ):
        rule = ("agent_tool_title", "format_mcp_initial_title")
    if (
        rule is None
        and relative_path == "crates/ui/src/components/collab/update_button.rs"
        and method_name in {"version_tooltip_message", "downloading_tooltip_message"}
    ):
        rule = ("tooltip", f"UpdateButton.{method_name}")
    if rule is None and relative_path == "crates/lsp_locations/src/lsp_locations.rs":
        if method_name == "placeholder":
            rule = ("placeholder", "LspPickerKind.placeholder")
        elif method_name == "empty_message":
            rule = ("empty_state", "LspPickerKind.empty_message")
    if (
        rule is None
        and relative_path == "crates/tabular_data_preview/src/renderer/table_header.rs"
        and method_name == "format_filter_label"
    ):
        rule = ("context_menu_entry", "format_filter_label")
    if (
        rule is None
        and relative_path == "crates/agent_ui/src/unicode_confusables.rs"
        and method_name == "well_known_name"
    ):
        rule = ("unicode_confusable_description", "well_known_name")
    if rule is None and _is_update_title_tool_path(relative_path):
        if method_name == "title_for_input":
            rule = ("agent_tool_title", "UpdateTitleTool.title_for_input")
        elif method_name == "run":
            rule = ("agent_tool_output", "UpdateTitleTool.run")
        elif method_name == "normalize_title":
            rule = ("agent_tool_error", "UpdateTitleTool.normalize_title")
    if rule is None and _is_terminal_tool_path(relative_path):
        if method_name == "sandbox_approval_title":
            rule = ("sandbox_permission_title", "sandbox_approval_title")
        elif method_name in {"network_clause", "format_hosts_clause"}:
            rule = ("sandbox_permission_title", "sandbox_approval_title")
        elif method_name == "write_path_summary":
            rule = ("sandbox_permission_path_summary", "write_path_summary")
    if (
        rule is None
        and relative_path == "crates/acp_thread/src/terminal.rs"
        and method_name == "user_facing_message"
    ):
        rule = ("sandbox_error_message", "LinuxWslSandboxError.user_facing_message")
    if rule is None and _is_git_graph_path(relative_path) and method_name == "format_timestamp":
        rule = ("git_timestamp_fallback", "git_graph.format_timestamp")
    if (
        rule is None
        and _is_agent_draft_prompt_store_path(relative_path)
        and method_name == "empty_draft_placeholder_label"
    ):
        rule = ("agent_thread_title", "empty_draft_placeholder_label")
    if rule is None and _is_git_panel_path(relative_path):
        if method_name == "title":
            rule = ("git_section_title", "GitHeaderEntry.title")
        elif method_name == "commit_button_title":
            rule = ("button", "commit_button_title")
        elif method_name == "configure_commit_button":
            rule = ("tooltip", "configure_commit_button")
    if rule is None and _is_git_multi_diff_view_path(relative_path) and method_name == "title":
        rule = ("git_diff_title", "MultiDiffView.title")
    if (
        rule is None
        and _is_git_staged_or_unstaged_diff_path(relative_path)
        and method_name == "tab_tooltip_text"
    ):
        rule = ("tab_tooltip", "tab_tooltip_text")
    if rule is None and _is_inline_prompt_editor_path(relative_path) and method_name in {
        "tooltip_interrupt",
        "tooltip_restart",
        "tooltip_accept",
    }:
        rule = ("inline_prompt_tooltip", f"GenerationMode.{method_name}")
    if rule is None and _is_keymap_editor_path(relative_path) and method_name == "render_no_matches_hint":
        rule = ("empty_state", "render_no_matches_hint")
    if rule is None and _is_search_path(relative_path) and method_name == "label":
        rule = ("search_option_label", "SearchOption.label")
    if (
        rule is None
        and _is_ui_utils_path(relative_path)
        and method_name == "reveal_in_file_manager_label"
    ):
        rule = ("platform_action_label", "reveal_in_file_manager_label")
    if (
        rule is None
        and _is_git_worktree_picker_path(relative_path)
        and method_name == "creation_blocked_reason"
    ):
        rule = ("git_worktree_picker_disabled_reason", "creation_blocked_reason")
    if (
        rule is None
        and _is_add_llm_provider_modal_path(relative_path)
        and method_name == "description"
    ):
        rule = ("llm_provider_description", "LlmCompatibleProvider.description")
    if (
        rule is None
        and _is_language_model_provider_path(relative_path)
        and method_name
        in {"authentication_error_message", "missing_credentials_error_message"}
    ):
        rule = ("provider_credential_error", f"LanguageModelProvider.{method_name}")
    if (
        rule is None
        and method_name in {"primary_message", "secondary_message"}
        and _is_trait_impl_method(source_bytes, node, "WorkspaceError")
    ):
        rule = ("workspace_error_message", f"WorkspaceError.{method_name}")
    if rule is None and _is_editor_code_context_menus_path(relative_path):
        if method_name == "completion_kind_name":
            rule = ("completion_kind_tooltip", "completion_kind_name")
    if rule is None and _is_time_format_path(relative_path) and method_name in {
        "format_absolute_date",
        "format_absolute_timestamp",
        "format_absolute_date_medium",
        "format_relative_time",
        "format_relative_date",
        "format_compound_year_month",
        "format_timestamp_naive_date",
        "format_timestamp_naive",
    }:
        rule = ("relative_time", "time_format")
    if rule is None and _is_workspace_welcome_path(relative_path) and method_name == "project_name":
        rule = ("project_name_fallback", "project_name")
    if rule is None:
        return []

    kind, call_name = rule
    occurrences: list[StringOccurrence] = []
    literal_nodes = _string_literal_nodes(body_node)
    if call_name == "initial_title":
        literal_nodes = [
            literal_node
            for literal_node in literal_nodes
            if not _is_json_lookup_key(source_bytes, literal_node)
        ]
    for literal_node in literal_nodes:
        literal = _node_text(source_bytes, literal_node)
        source = parse_rust_string_literal(literal)
        if source == "":
            continue
        if call_name == "reveal_in_file_manager_label" and not source.startswith("Reveal in "):
            continue
        if not _return_method_source_allowed(call_name, source):
            continue
        occurrences.append(
            StringOccurrence(
                source=source,
                file=relative_path,
                line=literal_node.start_point[0] + 1,
                call=call_name,
                kind=kind,
                start_byte=literal_node.start_byte,
                end_byte=literal_node.end_byte,
            )
        )
    return occurrences


def _return_method_source_allowed(call_name: str, source: str) -> bool:
    if call_name == "time_format":
        return source in TIME_FORMAT_SOURCES
    if call_name == "project_name":
        return source == "Untitled"
    if call_name == "sandbox_approval_title":
        return source in SANDBOX_APPROVAL_TITLE_SOURCES
    if call_name == "write_path_summary":
        return source in SANDBOX_WRITE_PATH_SUMMARY_SOURCES
    if call_name == "git_graph.format_timestamp":
        return source in GIT_GRAPH_TIMESTAMP_FALLBACK_SOURCES
    if call_name == "LinuxWslSandboxError.user_facing_message":
        return source in LINUX_WSL_SANDBOX_ERROR_SOURCES
    return True


def _is_trait_impl_method(source_bytes: bytes, node, trait_name: str) -> bool:
    current = node.parent
    while current is not None:
        if current.type == "impl_item":
            header = _node_text(source_bytes, current)
            header = header.split("{", 1)[0]
            return f"impl {trait_name} for " in header
        current = current.parent
    return False


def _string_literal_nodes(node) -> list:
    literals = []
    if node.type == "string_literal":
        literals.append(node)
    for child in node.named_children:
        literals.extend(_string_literal_nodes(child))
    return literals


def _is_json_lookup_key(source_bytes: bytes, node) -> bool:
    current = node.parent
    while current is not None:
        if current.type == "function_item":
            return False
        if current.type == "call_expression":
            function_node = current.child_by_field_name("function")
            arguments_node = current.child_by_field_name("arguments")
            call = _node_text(source_bytes, function_node) if function_node is not None else ""
            if arguments_node is not None and _node_contains(arguments_node, node) and (
                call.endswith(".get") or call.endswith(".pointer")
            ):
                return True
        current = current.parent
    return False


def _node_contains(parent, child) -> bool:
    return parent.start_byte <= child.start_byte and child.end_byte <= parent.end_byte


def _visible_literal_nodes(
    source_bytes: bytes,
    node,
    *,
    allow_unwrap_or: bool = False,
    allow_expression_statement: bool = False,
) -> list:
    if node.type == "string_literal":
        return [node]
    if node.type == "identifier":
        return _visible_literal_nodes_for_local_binding(
            source_bytes,
            node,
            allow_unwrap_or=allow_unwrap_or,
        )
    if node.type == "macro_invocation":
        macro_node = node.child_by_field_name("macro")
        macro_name = _node_text(source_bytes, macro_node) if macro_node is not None else ""
        if macro_name in {"format", "indoc"}:
            first = _first_string_literal(node)
            return [first] if first is not None else []
        return []
    passthrough_node_types = {
        "if_expression",
        "match_expression",
        "block",
        "else_clause",
        "closure_expression",
        "let_declaration",
        "match_block",
        "match_arm",
        "parenthesized_expression",
        "reference_expression",
        "array_expression",
        "arguments",
        "tuple_expression",
        "field_expression",
    }
    if allow_expression_statement:
        passthrough_node_types = passthrough_node_types | {"expression_statement"}
    if node.type in passthrough_node_types:
        return [
            literal
            for child in node.children
            for literal in _visible_literal_nodes(
                source_bytes,
                child,
                allow_unwrap_or=allow_unwrap_or,
                allow_expression_statement=allow_expression_statement,
            )
        ]
    if node.type == "call_expression":
        function_node = node.child_by_field_name("function")
        call = _node_text(source_bytes, function_node) if function_node is not None else ""
        if call in {
            "SharedString::from",
            "SharedString::new",
            "SharedString::new_static",
            "Some",
        } or call.endswith(".into") or call.endswith(".clone") or call.endswith(".to_string") or (
            allow_unwrap_or and call.endswith(".unwrap_or")
        ):
            return [
                literal
                for child in node.children
                for literal in _visible_literal_nodes(
                    source_bytes,
                    child,
                    allow_unwrap_or=allow_unwrap_or,
                    allow_expression_statement=allow_expression_statement,
                )
            ]
    return []


def _visible_literal_nodes_for_local_binding(
    source_bytes: bytes,
    node,
    *,
    allow_unwrap_or: bool = False,
) -> list:
    name = _node_text(source_bytes, node)
    current = node.parent
    while current is not None:
        if current.type == "block":
            literals = _literal_nodes_from_prior_let_binding(
                source_bytes,
                current,
                name,
                node.start_byte,
                allow_unwrap_or=allow_unwrap_or,
            )
            if literals:
                return literals
        current = current.parent
    return []


def _literal_nodes_from_prior_let_binding(
    source_bytes: bytes,
    block_node,
    name: str,
    before_byte: int,
    *,
    allow_unwrap_or: bool = False,
) -> list:
    matched_literals: list = []
    for child in block_node.named_children:
        if child.end_byte >= before_byte:
            break
        if child.type != "let_declaration":
            continue

        pattern_node = child.child_by_field_name("pattern")
        value_node = child.child_by_field_name("value")
        if pattern_node is None or value_node is None:
            continue
        binds_name = _pattern_binds_name(source_bytes, pattern_node, name)
        if not binds_name:
            continue

        matched_literals = _visible_literal_nodes_for_pattern_binding(
            source_bytes,
            pattern_node,
            value_node,
            name,
            allow_unwrap_or=allow_unwrap_or,
        )
    return matched_literals


def _pattern_binds_name(source_bytes: bytes, pattern_node, name: str) -> bool:
    if _node_text(source_bytes, pattern_node) == name:
        return True
    if pattern_node.type not in {"tuple_pattern", "tuple_struct_pattern"}:
        return False
    return any(_node_text(source_bytes, child) == name for child in pattern_node.named_children)


def _visible_literal_nodes_for_pattern_binding(
    source_bytes: bytes,
    pattern_node,
    value_node,
    name: str,
    *,
    allow_unwrap_or: bool = False,
) -> list:
    if _node_text(source_bytes, pattern_node) == name:
        return _visible_literal_nodes(
            source_bytes,
            value_node,
            allow_unwrap_or=allow_unwrap_or,
        )
    if pattern_node.type not in {"tuple_pattern", "tuple_struct_pattern"}:
        return []

    index = _tuple_pattern_index_for_name(source_bytes, pattern_node, name)
    if index is None:
        return []

    return _visible_literal_nodes_for_tuple_index(
        source_bytes,
        value_node,
        index,
        allow_unwrap_or=allow_unwrap_or,
    )


def _tuple_pattern_index_for_name(source_bytes: bytes, pattern_node, name: str) -> int | None:
    for index, child in enumerate(pattern_node.named_children):
        if _node_text(source_bytes, child) == name:
            return index
    return None


def _visible_literal_nodes_for_tuple_index(
    source_bytes: bytes,
    node,
    index: int,
    *,
    allow_unwrap_or: bool = False,
) -> list:
    if node.type == "tuple_expression":
        values = node.named_children
        if index >= len(values):
            return []
        return _visible_literal_nodes(
            source_bytes,
            values[index],
            allow_unwrap_or=allow_unwrap_or,
        )
    if node.type == "if_expression":
        return [
            literal
            for child in node.named_children
            for literal in _visible_literal_nodes_for_tuple_index(
                source_bytes,
                child,
                index,
                allow_unwrap_or=allow_unwrap_or,
            )
        ]
    if node.type in {"block", "else_clause", "match_expression", "match_block", "match_arm"}:
        return [
            literal
            for child in node.named_children
            for literal in _visible_literal_nodes_for_tuple_index(
                source_bytes,
                child,
                index,
                allow_unwrap_or=allow_unwrap_or,
            )
        ]
    return []


def _nearest_struct_name(source_bytes: bytes, node) -> str | None:
    current = node.parent
    while current is not None:
        if current.type == "struct_expression":
            name_node = current.child_by_field_name("name")
            if name_node is not None:
                return _node_text(source_bytes, name_node)
            return None
        current = current.parent
    return None


def _field_name(source_bytes: bytes, node) -> str | None:
    for child in node.named_children:
        if child.type == "field_identifier":
            return _node_text(source_bytes, child)
    return None


def _first_string_literal(node):
    if node.type == "string_literal":
        return node
    for child in node.named_children:
        found = _first_string_literal(child)
        if found is not None:
            return found
    return None


def _extract_line_candidates(source: str, relative_path: str) -> list[StringOccurrence]:
    candidates: list[StringOccurrence] = []
    byte_offset = 0
    in_announcement_bullets = False
    pending_multiline_pattern: LinePattern | None = None
    for line_index, line in enumerate(source.splitlines(keepends=True), start=1):
        if _is_non_doc_comment_line(line, relative_path):
            byte_offset += len(line.encode("utf-8"))
            continue

        if pending_multiline_pattern is not None:
            matches = _occurrences_for_line_pattern(
                pending_multiline_pattern,
                line,
                byte_offset,
                line_index,
                relative_path,
            )
            candidates.extend(matches)
            if matches:
                pending_multiline_pattern = None

        for pattern in _line_patterns_for_path(relative_path, line, in_announcement_bullets):
            candidates.extend(
                _occurrences_for_line_pattern(
                    pattern,
                    line,
                    byte_offset,
                    line_index,
                    relative_path,
                )
            )
        if _is_announcement_path(relative_path):
            if "bullet_items:" in line and "vec![" in line:
                in_announcement_bullets = True
            if in_announcement_bullets and "]," in line:
                in_announcement_bullets = False
        pending_multiline_pattern = (
            _pending_multiline_pattern_for_line(line, relative_path) or pending_multiline_pattern
        )
        byte_offset += len(line.encode("utf-8"))
    return candidates


AGENT_DIRTY_BUFFER_PROMPT_MESSAGES = {
    "This file has unsaved changes. Do you want to save or discard them before the agent continues editing?",
    "This file has unsaved changes and the agent wants to overwrite it.",
}


def _collapse_rust_string_line_continuations(literal: str) -> str:
    return re.sub(r"\\\r?\n[ \t]*", "", literal)


def _extract_agent_dirty_buffer_prompt_occurrences(
    source_bytes: bytes,
    relative_path: str,
) -> list[StringOccurrence]:
    if not _is_agent_tool_permissions_path(relative_path):
        return []

    parser = _rust_parser()
    tree = parser.parse(source_bytes)
    if tree is None:
        return []

    occurrences: list[StringOccurrence] = []
    for node in _walk(tree.root_node):
        if node.type != "string_literal":
            continue

        literal = _node_text(source_bytes, node)
        source = parse_rust_string_literal(_collapse_rust_string_line_continuations(literal))
        if source not in AGENT_DIRTY_BUFFER_PROMPT_MESSAGES:
            continue

        occurrences.append(
            StringOccurrence(
                source=source,
                file=relative_path,
                line=node.start_point[0] + 1,
                call="authorize_dirty_buffer",
                kind="prompt_message",
                start_byte=node.start_byte,
                end_byte=node.end_byte,
            )
        )
    return occurrences


def _extract_agent_permission_option_occurrences(
    source: str,
    relative_path: str,
) -> list[StringOccurrence]:
    if not _is_agent_permission_options_path(relative_path):
        return []

    occurrences: list[StringOccurrence] = []
    byte_offset = 0
    pending_literals: list[tuple[str, int, int, int]] | None = None
    pending_depth = 0
    pending_kind_line: int | None = None
    for line_index, line in enumerate(source.splitlines(keepends=True), start=1):
        search_start = 0
        while pending_literals is None:
            start = line.find("PermissionOption::new(", search_start)
            if start == -1:
                break
            pending_literals = []
            pending_depth = _paren_delta(line[start:])
            pending_kind_line = line_index if "PermissionOptionKind::" in line[start:] else None
            _append_permission_option_line_literals(
                pending_literals,
                line,
                byte_offset,
                line_index,
                start,
            )
            search_start = start + len("PermissionOption::new(")
            if pending_depth <= 0:
                _append_permission_option_occurrence(
                    occurrences,
                    pending_literals,
                    pending_kind_line,
                    relative_path,
                )
                pending_literals = None
                pending_kind_line = None

        if pending_literals is not None and "PermissionOption::new(" not in line:
            if "PermissionOptionKind::" in line:
                pending_kind_line = line_index
            _append_permission_option_line_literals(
                pending_literals,
                line,
                byte_offset,
                line_index,
                0,
            )
            pending_depth += _paren_delta(line)
            if pending_depth <= 0:
                _append_permission_option_occurrence(
                    occurrences,
                    pending_literals,
                    pending_kind_line,
                    relative_path,
                )
                pending_literals = None
                pending_kind_line = None

        byte_offset += len(line.encode("utf-8"))
    return occurrences


def _append_permission_option_line_literals(
    literals: list[tuple[str, int, int, int]],
    line: str,
    byte_offset: int,
    line_index: int,
    start_column: int,
) -> None:
    for match in RUST_STRING_LITERAL_PATTERN.finditer(line, start_column):
        literals.append(
            (
                match.group(0),
                line_index,
                byte_offset + len(line[: match.start()].encode("utf-8")),
                byte_offset + len(line[: match.end()].encode("utf-8")),
            )
        )


def _append_permission_option_occurrence(
    occurrences: list[StringOccurrence],
    literals: list[tuple[str, int, int, int]],
    kind_line: int | None,
    relative_path: str,
) -> None:
    if not literals:
        return
    candidate_literals = literals
    if kind_line is not None:
        before_kind = [literal for literal in literals if literal[1] < kind_line]
        if before_kind:
            label_line = max(literal[1] for literal in before_kind)
            candidate_literals = [literal for literal in before_kind if literal[1] == label_line]
    elif len(literals) >= 2:
        candidate_literals = [literals[1]]

    raw, line_index, start_byte, end_byte = candidate_literals[0]
    occurrences.append(
        StringOccurrence(
            source=parse_rust_string_literal(raw),
            file=relative_path,
            line=line_index,
            call="PermissionOption::new",
            kind="permission_option",
            start_byte=start_byte,
            end_byte=end_byte,
        )
    )


def _extract_exact_line_literal_occurrences(
    source: str,
    relative_path: str,
) -> list[StringOccurrence]:
    rules: list[tuple[re.Pattern[str], str, str, set[str]]] = []
    if relative_path == "crates/which_key/src/pending_bindings.rs":
        rules.append(
            (
                re.compile(r'^\s*const HEADER_LABEL:\s*&str\s*=\s*("(?:\\.|[^"\\])*");'),
                "label",
                "PendingBindings.HEADER_LABEL",
                {"is waiting for more keys…"},
            )
        )
    if relative_path == "crates/agent_ui/src/agent_registry_ui.rs":
        rules.append(
            (
                re.compile(r'^\s*const TITLE:\s*&str\s*=\s*("(?:\\.|[^"\\])*");'),
                "headline",
                "AgentRegistryPage.TITLE",
                {"ACP Registry"},
            )
        )
    if _is_agent_conversation_view_path(relative_path):
        rules.append(
            (
                re.compile(r'("(?:\\.|[^"\\])*")\.into\(\)'),
                "loading_label",
                "loading_fallback",
                {"Loading…"},
            )
        )
    if relative_path == "crates/agent_ui/src/conversation_view/thread_view.rs":
        rules.append(
            (
                re.compile(r'\bformat!\(\s*("(?:\\.|[^"\\])*")\s*\)\.into\(\)'),
                "tooltip",
                "tool_call_icon_tooltip",
                AGENT_TOOL_CALL_ICON_TOOLTIP_FORMAT_SOURCES,
            )
        )
        rules.append(
            (
                re.compile(r'\bSome\(\s*("(?:\\.|[^"\\])*")\.into\(\)\s*\)'),
                "tooltip",
                "tool_call_icon_tooltip",
                AGENT_TOOL_CALL_ICON_TOOLTIP_SOURCES,
            )
        )
    if relative_path in SUBSCRIPTION_AUTH_ERROR_PATHS:
        # Stored in `last_auth_error` and rendered by the provider
        # configuration view as a `Label`.
        rules.append(
            (
                re.compile(r'("(?:\\.|[^"\\])*")\.into\(\)'),
                "provider_credential_error",
                "SubscriptionState.last_auth_error",
                SUBSCRIPTION_AUTH_ERROR_SOURCES,
            )
        )
    if relative_path == "crates/acp_thread/src/acp_thread.rs":
        # The file has no allowlist-literal rule on purpose: its inline test
        # module repeats these strings in assertions. The line shapes below
        # only match the production sites.
        rules.append(
            (
                re.compile(r'("(?:\\.|[^"\\])*")\.into\(\)'),
                "thread_error_message",
                "ContentBlock.unsupported",
                ACP_THREAD_UNSUPPORTED_IMAGE_SOURCES,
            )
        )
        rules.append(
            (
                re.compile(r'^\s*("(?:\\.|[^"\\])*")\s*$'),
                "thread_error_message",
                "ContentBlock.unsupported",
                ACP_THREAD_UNSUPPORTED_CONTENT_SOURCES,
            )
        )
        rules.append(
            (
                re.compile(r'("(?:\\.|[^"\\])*")\.into\(\)'),
                "agent_tool_title",
                "AcpThread.missing_tool_call",
                ACP_THREAD_MISSING_TOOL_CALL_SOURCES,
            )
        )
        rules.append(
            (
                re.compile(r'\|\|\s*("(?:\\.|[^"\\])*")\.into\(\)'),
                "agent_tool_title",
                "ToolCall.label_text",
                ACP_THREAD_TOOL_CALL_FALLBACK_SOURCES,
            )
        )
    if _is_git_graph_path(relative_path):
        rules.append(
            (
                re.compile(r'("(?:\\.|[^"\\])*")\.into\(\)'),
                "loading_label",
                "git_graph_loading_fallback",
                {"Loading…"},
            )
        )
    if _is_editor_header_path(relative_path):
        rules.append(
            (
                re.compile(r'("(?:\\.|[^"\\])*")\.into\(\)'),
                "path_fallback_label",
                "editor_header_fallback",
                {"untitled"},
            )
        )
    if relative_path == "crates/multi_buffer/src/multi_buffer.rs":
        rules.append(
            (
                re.compile(
                    r'\bpub const DEFAULT_TITLE\s*:\s*&str\s*=\s*("(?:\\.|[^"\\])*")'
                ),
                "default_title",
                "MultiBuffer::DEFAULT_TITLE",
                {"untitled"},
            )
        )
    if not rules:
        return []

    occurrences: list[StringOccurrence] = []
    byte_offset = 0
    for line_index, line in enumerate(source.splitlines(keepends=True), start=1):
        for pattern, kind, call, allowed_sources in rules:
            for match in pattern.finditer(line):
                raw = match.group(1)
                parsed = parse_rust_string_literal(raw)
                if parsed not in allowed_sources:
                    continue
                occurrences.append(
                    StringOccurrence(
                        source=parsed,
                        file=relative_path,
                        line=line_index,
                        call=call,
                        kind=kind,
                        start_byte=byte_offset
                        + len(line[: match.start(1)].encode("utf-8")),
                        end_byte=byte_offset + len(line[: match.end(1)].encode("utf-8")),
                    )
                )
        byte_offset += len(line.encode("utf-8"))
    return occurrences


# Indirect UI values whose consumers are outside the literal's expression.
# Scope these to their production function, since several files repeat the
# same text in assertions, protocol handling, or diagnostic output.
NATIVE_CONTENT_ERROR_SOURCES = {
    "Native agent does not support this embedded resource variant",
    "Native agent does not support this content block variant",
}

FUNCTION_UI_LITERAL_RULES: dict[str, dict[str, tuple[set[str], str]]] = {
    "crates/agent_ui/src/agent_registry_ui.rs": {
        "render_empty_state": (
            {
                "Loading registry...",
                "Failed to load the agent registry. Please check your connection and try again.",
                "No agents available.",
                "No agents match your search.",
                "No installed agents.",
                "No installed agents match your search.",
                "No uninstalled agents.",
                "No uninstalled agents match your search.",
            },
            "empty_state",
        ),
        "registry_card": (
            {
                "Visit Agent Repository",
                "Visit Agent Website",
                "View Agent License or Terms of Service",
            },
            "tooltip",
        ),
    },
    "crates/agent_ui/src/ui/registry.rs": {
        "RegistryFilter::buttons": ({"All", "Installed", "Not Installed"}, "toggle_button"),
    },
    "crates/agent_ui/src/thread_metadata_store.rs": {
        "sync_session_title": (
            {
                "Title saved in Zed. Could not connect to the agent: {error}",
                "Title saved in Zed. The agent could not save it: {error:#}",
            },
            "notification_error",
        ),
    },
    "crates/openai_subscribed/src/openai_subscribed.rs": {
        "list_models": (
            {"ChatGPT models request failed (HTTP {status}): {}"},
            "provider_model_error",
        ),
    },
    # ResourceApprovalNotification renders styled spans, then the execution
    # bill's reasons. Keep package names, paths and executable arguments intact.
    "crates/workspace/src/notifications.rs": {
        "ResourceApprovalNotification::render": ({"Allow", "Deny"}, "button"),
    },
    "crates/managed_resources/src/managed_resources.rs": {
        "ResourcePermissionRequest::summary": (
            {
                "manage this binary",
                " (check for updates, download and update)",
                "Extension {id}",
                "Debugger {name}",
                "Language server {name}",
                "Formatter {name}",
                "Agent server {name}",
                " wants to ",
            },
            "prompt_fragment",
        ),
        "ResourcePermissionRequest::details": ({"npm runtime: {}"}, "prompt_detail"),
    },
    "crates/managed_resources/src/commands.rs": {
        "ResourceCommand::description": (
            {
                "validate the bundled npm runtime",
                " with ",
                "get the Node.js executable path",
                "query the npm registry",
                " for the latest version of ",
                " matching ",
                "install npm packages",
                " in ",
                "run npm",
            },
            "prompt_fragment",
        ),
    },
    "crates/copilot/src/copilot.rs": {
        "get_copilot_lsp": ({"Set up the Copilot language server"}, "prompt_detail"),
    },
    "crates/extension_host/src/wasm_host/wit/since_v0_8_0.rs": {
        "node_binary_path": ({"Locate Node.js"}, "prompt_detail"),
        "npm_package_latest_version": (
            {"Find the latest version of {package_name}"}, "prompt_detail",
        ),
        "npm_package_installed_version": (
            {"Find the installed version of {package_name}"}, "prompt_detail",
        ),
        "npm_install_package": (
            {"Install npm package {package_name}@{version}"}, "prompt_detail",
        ),
    },
    "crates/languages/src/npm.rs": {
        "NpmInstaller::new": ({"Set up the language server"}, "prompt_detail"),
    },
    "crates/prettier/src/prettier.rs": {
        "start": ({"Start the Prettier server"}, "prompt_detail"),
    },
    "crates/project/src/agent_server_store.rs": {
        "prepare_login_command": (
            {"Agent login", "Run the agent's terminal login command"}, "prompt_detail",
        ),
        "get_command": (
            {"Start the registry agent", "Set up the registry agent"}, "prompt_detail",
        ),
    },
    "crates/project/src/debugger/session.rs": {
        "spawn_companion": ({"Start the browser debug companion"}, "prompt_detail"),
        "get_or_install_companion": ({"Set up the browser debug companion"}, "prompt_detail"),
    },
    "crates/project/src/prettier_store.rs": {
        "install_prettier_packages": ({"Install Prettier and its plugins"}, "prompt_detail"),
    },
    "crates/dap/src/transport.rs": {
        "StdioTransport::start": (
            {"Timed out waiting for the TCP debug adapter proxy for {address}"},
            "workspace_error_message",
        ),
        "read_tcp_proxy_startup": (
            {
                "TCP debug adapter proxy exited before reporting startup",
                "Invalid TCP debug adapter proxy startup response",
                "{error:#}\nStartup stderr:\n{stderr}",
            },
            "workspace_error_message",
        ),
    },
    "crates/project/src/git_store.rs": {
        "get_permalink_to_line": ({"no permalink available"}, "workspace_error_message"),
        "get_file_permalink": ({"no permalink available"}, "workspace_error_message"),
    },
    "crates/zed/src/main.rs": {
        "restore_errors_message": (
            {
                "Failed to restore 1 workspace. Check logs for details.",
                "Failed to restore {} workspaces. Check logs for details.",
            },
            "toast",
        ),
    },
    "crates/agent_ui/src/config_options.rs": {
        "render": ({"On", "Off", "Enable", "Disable", "Unknown"}, "label"),
        "set_config_option_and_default": ({"Could not change agent option: {error:#}"}, "notification_error"),
    },
    "crates/sidebar/src/sidebar.rs": {
        "render_new_thread_button": ({"Create New Worktree…", "Create New Worktree in {}…"}, "menu_item"),
    },
    "crates/git/src/repository.rs": {
        "RealGitRepository::new": ({"no git binary found in PATH"}, "workspace_error_message"),
        "directory_name": ({"main worktree"}, "git_worktree_picker_label"),
    },
    "crates/git_ui_core/src/worktree_picker.rs": {
        "load_source_checkout": ({"main worktree"}, "git_worktree_picker_label"),
        "report_checkout_open_error": ({"worktree switch"}, "status_toast_fragment"),
    },
    "crates/git_ui_core/src/worktree_service.rs": {
        "handle_switch_worktree": ({"worktree switch"}, "status_toast_fragment"),
    },
    "crates/sandbox/src/windows_psec.rs": {
        "launcher_path": (
            {
                "could not find the Zed CLI, which starts sandboxed commands",
                "in a development build, run `cargo build -p cli`",
            },
            "sandbox_error_message",
        ),
        "check_version_supported": (
            {"this Windows build does not support Process Security Environment 1.0"},
            "sandbox_error_message",
        ),
        "exports": (
            {"Process Security Environment is unavailable: processmodel.dll is missing or incomplete"},
            "sandbox_error_message",
        ),
    },
    "crates/agent_skills/agent_skills.rs": {
        "write_skill_to_disk": (SKILL_CREATOR_ERROR_SOURCES, "skill_creator_error"),
        "existing_skill_path_error": (SKILL_CREATOR_ERROR_SOURCES, "skill_creator_error"),
        "format_skill_file": (SKILL_CREATOR_ERROR_SOURCES, "skill_creator_error"),
    },
    "crates/editor/src/editor.rs": {
        "meta_text": (
            {"{}-click to add a {secondary}\n{RIGHT_CLICK_HINT}"},
            "tooltip_meta",
        ),
    },
    "crates/git_ui_core/src/notifications.rs": {
        "git_error_toast_title": (
            {"Push rejected: fetch and integrate remote changes before pushing again", "git {action} failed"},
            "status_toast",
        ),
    },
    "crates/project_panel/src/project_panel.rs": {
        "explain_move_error": (
            {"Failed to move `{from}` to `{to}`. A file or folder already exists there."},
            "notification",
        ),
    },
    "crates/markdown_preview/src/markdown_preview_view.rs": {
        "tab_extra_context_menu_actions": ({"Show Source"}, "context_menu_action"),
    },
    "crates/acp_thread/src/content.rs": {
        "validate_prompt_content_for_v1": (
            {"This prompt contains content not supported by ACP v1"},
            "thread_error_message",
        ),
    },
    "crates/agent_ui/src/conversation_view.rs": {
        "plan_summary_label": ({"All Done", "Cancelled", "Finished", "{entry_count} Tasks"}, "label"),
        "handle_thread_event": ({"Agent stopped because of an error", "Agent connection lost. Reconnect to restore the conversation."}, "thread_error_message"),
        "initial_state": ({"Reconnecting requires full history replay. Saved input has been kept."}, "thread_error_message"),
        "authentication_failed": ({"Sign-in did not complete: {message}"}, "thread_error_message"),
        "copy_saved_input_button": ({"Failed to copy saved input: {error}"}, "thread_error_message"),
    },
    "crates/agent/src/agent.rs": {
        "build_available_commands_for_project": (
            {"Summarize the conversation so far to free up context"},
            "prompt_local_command_description",
        ),
        "send": (
            {"Native agent stopped with an error", "Native subagent returned an unsupported stop reason", "Subagent connection is not native", "The subagent stopped without a reason"},
            "thread_error_message",
        ),
    },
    "crates/agent_ui/src/conversation_view/subagent_card.rs": {
        "title": ({"Subagent Canceled", "Subagent Failed", "Spawning Agent…"}, "label"),
        "from_reported_state": (
            {"The subagent reached its token limit.",
             "The subagent reached its limit of model requests.",
             "The subagent's model refused to continue."},
            "thread_error_message",
        ),
    },
    "crates/editor/src/debugger_hover.rs": {
        "add_watch": ({"The debug session is no longer paused here", "Could not add watch: {error}"}, "input_error"),
        "load_children": ({"project is no longer available"}, "input_error"),
        "render_entries": ({"Loading…"}, "label"),
    },
    "crates/workspace/src/security_modal.rs": {
        "validate_trust_scope": ({"Home directory not available", "Path must be relative to the home directory"}, "workspace_security_error"),
    },
    "crates/settings_ui/src/pages/skill_creator.rs": {
        "write_skill_to_worktree": ({"You can't create skills in a project someone shared with you."}, "skill_creator_error"),
    },
    "crates/opencode/src/catalog.rs": {
        "parse_model_catalog": ({"OpenCode catalog is missing {provider_key}", "OpenCode model metadata did not contain any compatible models"}, "provider_model_error"),
    },
    "crates/project/src/project.rs": {
        "load_debugger_hover_children": ({"debug session is no longer available"}, "input_error"),
    },
    "crates/agent_servers/src/acp/v2.rs": {
        "apply_new_session_defaults": ({"Failed to apply default config option {config_id}", "Saved config default was not applied"}, "thread_error_message"),
    },
    "crates/dap_adapters/src/javascript.rs": {
        "install_dwarf_debugging": (
            {"Installing {} for WebAssembly debugging...", "Set up WebAssembly debugging"},
            "status_message",
        ),
        "get_installed_binary": ({"Start the JavaScript debug adapter"}, "prompt_detail"),
        "get_binary": ({"Failed to install {}: {error:#}"}, "status_message"),
    },
    "crates/agent/src/thread.rs": {
        "push_acp_agent_block": (NATIVE_CONTENT_ERROR_SOURCES, "thread_error_message"),
        "validate_content_block": (NATIVE_CONTENT_ERROR_SOURCES, "thread_error_message"),
        "from_content_block": (NATIVE_CONTENT_ERROR_SOURCES, "thread_error_message"),
    },
    "crates/language_models/src/provider/bedrock.rs": {
        "into_bedrock": (
            {
                "available_models entry `{}` sets max_output_tokens to 0; the output limit must be positive",
                "{} does not support forced tool use",
                "{} cannot accept tool calls in this thread. Choose another model or start a new thread.",
                "{} cannot accept images in this thread. Choose another model or start a new thread.",
            },
            "provider_model_error",
        ),
        "reset_auth": ({"Could not delete stored Bedrock credentials: {error:#}"}, "provider_credential_error"),
        "resolve_cached_request_auth": ({"Amazon Bedrock is not authenticated"}, "provider_credential_error"),
        "listing_message": (
            {
                "Zed keeps the earlier account list, which may be out of date. {error}",
                "A custom endpoint is configured.",
                "Zed shows the models that models.dev lists for your Region. {reason}",
            },
            "provider_model_error",
        ),
    },
    "crates/bedrock/src/capability_catalog.rs": {
        "parse_with_cache": ({"parsing the model capability catalog"}, "provider_model_error"),
        "from_provider": ({"the amazon-bedrock capability catalog contains no usable models"}, "provider_model_error"),
    },
    "crates/bedrock/src/model_catalog.rs": {
        "list_error": (
            {
                "{operation} was denied. Listing models requires the `bedrock:{operation}` permission: {details}",
                "{operation} failed: {details}",
            },
            "provider_model_error",
        ),
        "list_models": ({"model listing deadline exceeded"}, "provider_model_error"),
    },
    "crates/language_models/src/provider/model_catalog_cache.rs": {
        "fetch": ({"model catalog request to {url} timed out"}, "provider_model_error"),
        "fetch_resource": (
            {
                "requesting model catalog at {url}",
                "model catalog request to {url} returned {}",
                "unsupported model catalog content encoding: {encoding}",
            },
            "provider_model_error",
        ),
        "read_catalog_response": (
            {
                "model catalog response exceeds the {RESPONSE_LIMIT_BYTES}-byte limit",
                "model catalog response is not valid UTF-8",
            },
            "provider_model_error",
        ),
    },
    "crates/remote/src/transport/ssh.rs": {
        "parse_posix": (
            {
                "Missing remote shell",
                "Missing remote platform",
                "Missing remote OS version",
                "Missing remote OS version exit status",
            },
            "workspace_error_message",
        ),
        "parse_windows": (
            {
                "Missing remote shell",
                "Missing remote Windows architecture",
                "Missing remote OS version",
                "Missing remote OS version exit status",
                "Prebuilt remote servers are not yet available for windows-{architecture}. See https://zed.dev/docs/remote-development",
            },
            "workspace_error_message",
        ),
        "probe_environment_posix": ({"determining remote environment"}, "workspace_error_message"),
    },
    "crates/agent_ui/src/conversation_view/thread_view.rs": {
        "render_zed_payment_required_error": (
            {
                "You reached your free usage limit. Upgrade to Zed Pro for more prompts.",
                DELTA_PLAN_DESCRIPTION,
            },
            "thread_error_message",
        ),
        "render_token_usage": ({"{} token window"}, "label"),
        "subagent_label": ({"Subagent"}, "label"),
        "session_participant_label": ({"Main Agent"}, "label"),
        "submission_text_parts": ({"[Resource attachment]", "[Image attachment]", "[Audio attachment]", "[Unsupported attachment]"}, "label"),
        "render_recoverable_submissions": (
            {
                "Sending…", "Waiting…", "Connection lost", "Failed", "Cancelled", "Message",
                "The agent accepted this message but hasn't shown it yet.",
                "The agent accepted this message, then the connection was lost.",
                "The agent may already have acted on this message. Sending it again could run the same work twice.",
            },
            "label",
        ),
        "regenerate": ({"The conversation was rewound, but the message became read-only and was not resent."}, "thread_error_message"),
        "render_response_speed_picker": (
            {
                "Standard", "Fast", "Ultrafast", "Default Speed and Usage",
                "Faster Responses  •  Higher Usage", "Fastest Responses  •  Highest Usage",
            },
            "label",
        ),
    },
    "crates/agent_ui/src/message_editor.rs": {
        "set_source_message": ({"[Unsupported message content — this message cannot be edited or resent]", "\n[Unsupported message content — this message cannot be edited or resent]"}, "thread_error_message"),
    },
    "crates/agent_ui/src/ui/terminal_tool_header.rs": {
        "new": ({"Also possible by placing your cursor inside the terminal and using regular terminal bindings."}, "tooltip_meta"),
    },
    "crates/acp_thread/src/acp_thread.rs": {
        "ToolCallContent::to_markdown": ({"Session {}"}, "label"),
        "cancel_tool_call": ({"Unknown tool call", "This tool call cannot be stopped"}, "thread_error_message"),
        "cancel_terminal": ({"This terminal cannot be stopped"}, "thread_error_message"),
        "unsupported": ({"Audio content is not supported.", "Unknown content type is not supported.", "This content is not supported."}, "thread_error_message"),
        "from_prepared": ({"Unsupported tool call content."}, "thread_error_message"),
        "reject_agent_owned_submission": ({"The agent owns this session, so it does not accept prompts"}, "thread_error_message"),
    },
    "crates/acp_thread/src/connection.rs": {
        "cancel_tool_call": ({"Cancelling tool calls is not supported"}, "thread_error_message"),
        "cancel_terminal": ({"Cancelling terminals is not supported"}, "thread_error_message"),
    },
    "crates/acp_thread/src/diff.rs": {
        "new": ({"Diff preview unavailable: {error}\n\n{}"}, "thread_error_message"),
        "diff_change_label": ({"Added {}", "Deleted {}", "Modified {}", "Moved {} → {}", "Copied {} → {}", "Unsupported file operation"}, "label"),
    },
    "crates/git_ui/src/git_panel.rs": {
        "EntryMenuTitles::new": (
            {
                "Copy Path", "Copy Paths", "Copy Relative Path", "Copy Relative Paths",
                "Open Diff", "Open Diffs", "Open File Diff", "Open File Diffs",
                "View File", "View Files", "View File History", "View File Histories",
            },
            "context_menu_action",
        ),
        "revert_entries": ({"Trash ", "Trash", "changes", "unstaged changes", "Are you sure you want to restore ", "Restore File", "Are you sure you want to discard {changes} to ", "Discard Changes", "Discard {changes} to {tracked_count} files?", "Discard", "Trash {untracked_count} files?", "Discard {changes} to {tracked_count} files and trash {untracked_count} files?", "Discard and Trash", "Failed to revert changes"}, "prompt_message"),
        "build_context_menu": ({"File", "Files"}, "label"),
    },
    "crates/git_ui/src/solo_diff_view.rs": {
        "diff_base_label": ({"Uncommitted", "Unstaged", "Staged"}, "label"),
    },
    "crates/settings_profile_selector/src/settings_profile_selector.rs": {
        "display_name": ({"Disabled"}, "label"),
    },
    "crates/tabular_data_preview/src/parser.rs": {
        "parse_in_background": ({"Preview requires a single file"}, "input_error"),
        "from_json_lines": ({"Cannot preview JSONL line {}: expected a JSON object"}, "input_error"),
    },
    "crates/workspace/src/workspace.rs": {
        "prompt_for_open_path": ({"Open in This Window", "Open in New Window"}, "path_prompt"),
    },
}


def _function_ui_literal_rule(source_bytes: bytes, node, rules):
    function_name = None
    current = node.parent
    while current is not None:
        if current.type == "arguments" and "ResourceCommand::description" in rules:
            function = current.parent.child_by_field_name("function")
            if function is not None and _is_method_call(_node_text(source_bytes, function), "code"):
                return None
        if current.type == "macro_invocation":
            macro = current.child_by_field_name("macro")
            if macro is not None and _node_text(source_bytes, macro).startswith(("log::", "tracing::")):
                return None
        if current.type == "function_item" and function_name is None:
            name = current.child_by_field_name("name")
            if name is not None:
                function_name = _node_text(source_bytes, name)
        if current.type == "impl_item" and function_name is not None:
            impl_type = current.child_by_field_name("type")
            if impl_type is not None:
                qualified_name = f"{_node_text(source_bytes, impl_type)}::{function_name}"
                if qualified_name in rules:
                    function_name = qualified_name
        sibling = current.prev_named_sibling
        while sibling is not None and sibling.type == "attribute_item":
            attribute = _node_text(source_bytes, sibling)
            if re.search(r"#\[\s*(?:cfg\(\s*test\s*\)|(?:gpui::)?test\b)", attribute):
                return None
            sibling = sibling.prev_named_sibling
        current = current.parent
    rule = rules.get(function_name)
    if rule is None:
        return None
    sources, kind = rule
    return sources, kind, f"{function_name}.ui"


def _extract_allowed_literal_occurrences(
    source_bytes: bytes,
    relative_path: str,
) -> list[StringOccurrence]:
    rules = _allowed_literal_rules_for_path(relative_path)
    function_rules = FUNCTION_UI_LITERAL_RULES.get(relative_path, {})
    if not rules and not function_rules:
        return []

    parser = _rust_parser()
    tree = parser.parse(source_bytes)
    if tree is None:
        return []

    occurrences: list[StringOccurrence] = []
    for node in _walk(tree.root_node):
        if node.type != "string_literal":
            continue

        literal = _node_text(source_bytes, node)
        source = parse_rust_string_literal(_collapse_rust_string_line_continuations(literal))
        scoped_rule = _function_ui_literal_rule(source_bytes, node, function_rules) if function_rules else None
        node_rules = [*rules, scoped_rule] if scoped_rule is not None else rules
        for allowed_sources, kind, call in node_rules:
            if source not in allowed_sources:
                continue
            occurrences.append(
                StringOccurrence(
                    source=source,
                    file=relative_path,
                    line=node.start_point[0] + 1,
                    call=call,
                    kind=kind,
                    start_byte=node.start_byte,
                    end_byte=node.end_byte,
                )
            )
            break
    return occurrences


def _allowed_literal_rules_for_path(
    relative_path: str,
) -> list[tuple[set[str], str, str]]:
    rules: list[tuple[set[str], str, str]] = []
    if relative_path == "crates/editor/src/emmet_ext.rs":
        rules.append(
            (
                EMMET_INLINE_UI_SOURCES,
                "input_error",
                "Emmet.inline_input",
            )
        )
    if relative_path == "crates/agent_skills/agent_skills.rs":
        rules.append(
            (
                AGENT_SKILL_DESCRIPTION_UI_SOURCES,
                "input_error",
                "AgentSkills.description_validation",
            )
        )
    if relative_path == "crates/project/src/agent_server_store.rs":
        # Sent through `loading_status_tx` and rendered by `ConversationView`.
        rules.append(({"Installing {version}…"}, "loading_label", "AgentServer.loading_status"))
    if relative_path == "crates/zed/src/watcher_debug.rs":
        rules.append(
            (
                WATCHER_DEBUG_UI_SOURCES,
                "label",
                "WatcherDebug.ui",
            )
        )
    if relative_path == "crates/workspace/src/workspace.rs":
        rules.append(
            (
                {"copy file permalink", "open file permalink"},
                "status_toast_fragment",
                "show_file_permalink.action",
            )
        )
    if relative_path == "crates/agent/src/tools/ask_user_tool.rs":
        rules.append(
            (
                ASK_USER_TOOL_ANSWERED_TITLE_SOURCES,
                "agent_tool_title",
                "AskUserTool.answered_title",
            )
        )
        rules.append(
            (
                ASK_USER_TOOL_FIELD_TITLE_SOURCES,
                "elicitation_field_title",
                "AskUserTool.field_title",
            )
        )
    if relative_path == "crates/zed/src/zed/quick_action_bar/preview.rs":
        rules.append(
            (
                QUICK_ACTION_PREVIEW_TOOLTIP_SOURCES,
                "tooltip",
                "QuickActionBar.preview",
            )
        )
    if relative_path == "crates/agent_ui/src/conversation_view/thread_view.rs":
        rules.append(
            (
                TERMINAL_TRUNCATION_TOOLTIP_SOURCES,
                "tooltip",
                "TerminalToolHeader.truncated",
            )
        )
        rules.append(
            (
                AGENT_THREAD_SANDBOX_PATH_CAPTION_SOURCES,
                "sandbox_permission_path_caption",
                "captioned_path",
            )
        )
    if relative_path == "crates/acp_thread/src/terminal.rs":
        rules.append(
            (
                ACP_THREAD_SANDBOX_POLICY_ERROR_SOURCES,
                "sandbox_error_message",
                "SandboxWrap.to_policy",
            )
        )
    if relative_path == "crates/project_panel/src/undo.rs":
        rules.append(
            (
                PROJECT_PANEL_UNDO_ERROR_SOURCES,
                "project_panel_undo_error",
                "ProjectPanel.undo_error",
            )
        )
    if relative_path == "crates/tabular_data_preview/src/renderer/table_header.rs":
        rules.append(
            (
                TABULAR_DATA_FILTER_LIST_HEADER_SOURCES,
                "picker_section_header",
                "ColumnFilterListEntry::Header",
            )
        )
    if relative_path == "crates/settings/src/base_keymap_setting.rs":
        rules.append(
            (
                BASE_KEYMAP_OPTION_SOURCES,
                "picker_option",
                "BaseKeymap::OPTIONS",
            )
        )
    if relative_path == "crates/collab_ui/src/call_stats_modal.rs":
        rules.append(
            (
                CALL_DIAGNOSTIC_LABEL_SOURCES,
                "call_diagnostic_label",
                "CallDiagnostics.label",
            )
        )
    if relative_path == "crates/git_ui/src/commit_context_menu.rs":
        rules.append(
            (
                GIT_COMMIT_CONTEXT_HEADER_SOURCES,
                "context_menu_header",
                "commit_context_menu.header",
            )
        )
    if relative_path == "crates/git_ui/src/branch_picker.rs":
        rules.append(
            (
                GIT_BRANCH_FILTER_LABEL_SOURCES,
                "branch_filter_label",
                "BranchFilter.label",
            )
        )
    if relative_path == "crates/diagnostics/src/items.rs":
        rules.append(
            (
                DIAGNOSTICS_ARIA_LABEL_SOURCES,
                "accessibility_label",
                "diagnostics_aria_label",
            )
        )
    if relative_path == "crates/settings_ui/src/pages/skills_setup.rs":
        rules.append(
            (
                SKILL_DELETE_PROMPT_FRAGMENT_SOURCES,
                "prompt_fragment",
                "SkillSetup.delete_prompt",
            )
        )
    if relative_path == "crates/workspace/src/workspace.rs":
        rules.append(
            (
                WORKSPACE_DOCK_ARIA_LABEL_SOURCES,
                "accessibility_label",
                "workspace_dock_aria_label",
            )
        )
    if relative_path == "crates/askpass/src/askpass.rs":
        rules.append(
            (
                ASKPASS_PROMPT_SOURCES,
                "prompt_message",
                "askpass.signing_prompt",
            )
        )
    if _is_agent_completion_provider_path(relative_path):
        rules.append(
            (
                PROMPT_LOCAL_COMMAND_LABEL_SOURCES,
                "prompt_local_command_label",
                "PromptLocalCommand.label",
            )
        )
        rules.append(
            (
                PROMPT_LOCAL_COMMAND_DESCRIPTION_SOURCES,
                "prompt_local_command_description",
                "PromptLocalCommand.description",
            )
        )
    if _is_terminal_tool_path(relative_path):
        rules.append(
            (
                TERMINAL_TOOL_DENIAL_OUTPUT_SOURCES,
                "agent_tool_output",
                "terminal_tool.permission_denied_output",
            )
        )
    if _is_agent_thread_path(relative_path):
        rules.append(
            (
                AGENT_COMPACTION_ERROR_SOURCES,
                "thread_error_message",
                "AgentThread.compaction_error",
            )
        )
        rules.append(
            (
                AGENT_THREAD_TOOL_ERROR_SOURCES,
                "agent_tool_error",
                "AgentThread.tool_error",
            )
        )
        rules.append(
            (
                AGENT_THREAD_PERMISSION_LABEL_SOURCES,
                "permission_option",
                "AgentThread.permission_option",
            )
        )
    if relative_path == "crates/agent/src/agent.rs":
        rules.append((SUBAGENT_ERROR_SOURCES, "agent_tool_error", "NativeSubagentHandle.error"))
    if relative_path == "crates/agent/src/tools/spawn_agent_tool.rs":
        rules.append((SUBAGENT_RESUME_ERROR_SOURCES, "agent_tool_error", "NativeSubagentHandle.error"))
    if _is_agent_thread_view_path(relative_path):
        rules.append(
            (
                AGENT_THREAD_ERROR_CALLOUT_SOURCES,
                "callout_description",
                "AgentThread.error_callout",
            )
        )
        rules.append(
            (
                AGENT_THREAD_SANDBOX_NOTICE_SOURCES,
                "sandbox_status_message",
                "AgentThread.sandbox_notice",
            )
        )
        rules.append(
            (
                AGENT_THREAD_MODEL_NOT_AVAILABLE_TITLE_SOURCES,
                "callout_title",
                "render_model_not_available_error",
            )
        )
        rules.append(
            (
                AGENT_THREAD_MODEL_NOT_AVAILABLE_DESCRIPTION_SOURCES,
                "callout_description",
                "render_model_not_available_error",
            )
        )
    if _is_agent_skills_path(relative_path):
        rules.append(
            (
                AGENT_SKILL_SHARE_LINK_ERROR_SOURCES,
                "skill_share_link_error",
                "decode_skill_share_link",
            )
        )
    if _is_agent_panel_path(relative_path):
        rules.append(
            (
                AGENT_PANEL_TOOL_ERROR_SOURCES,
                "agent_tool_error",
                "AgentPanel.agent_tool_error",
            )
        )
        rules.append(
            (
                AGENT_PANEL_TOOL_WARNING_SOURCES,
                "agent_tool_warning",
                "AgentPanel.agent_tool_warning",
            )
        )
    if _is_skill_creator_page_path(relative_path):
        rules.append(
            (
                SKILL_CREATOR_ERROR_SOURCES,
                "skill_creator_error",
                "SkillCreator.error",
            )
        )
    if _is_add_llm_provider_modal_path(relative_path):
        rules.append(
            (
                ADD_LLM_PROVIDER_VALIDATION_ERROR_SOURCES,
                "llm_provider_validation_error",
                "AddLlmProvider.validation_error",
            )
        )
    if _is_settings_ui_path(relative_path):
        rules.append(
            (
                SETTINGS_FORM_VALIDATION_SOURCES,
                "settings_form_validation",
                "SettingsForm.validation",
            )
        )
    if _is_sandbox_settings_page_path(relative_path):
        rules.append(
            (
                SANDBOX_SETTINGS_DESCRIPTION_SOURCES,
                "settings_page_description",
                "SandboxSettings.description",
            )
        )
        rules.append(
            (
                SANDBOX_SETTINGS_VALIDATION_SOURCES,
                "settings_form_validation",
                "SandboxSettings.validation",
            )
        )
    if _is_agent_thread_view_path(relative_path):
        rules.append(
            (
                AGENT_THREAD_SANDBOX_STATUS_SOURCES,
                "sandbox_status_message",
                "AgentThread.sandbox_status",
            )
        )
    if _is_llm_providers_page_path(relative_path):
        rules.append(
            (
                ADD_LLM_PROVIDER_VALIDATION_ERROR_SOURCES,
                "llm_provider_validation_error",
                "AddLlmProvider.validation_error",
            )
        )
    if _is_language_model_provider_path(relative_path):
        rules.append(
            (
                LANGUAGE_MODEL_PROVIDER_INLINE_TITLE_SOURCES,
                "inline_title",
                "LanguageModelProvider.inline_title",
            )
        )
        rules.append(
            (
                LANGUAGE_MODEL_PROVIDER_INLINE_DESCRIPTION_SOURCES,
                "inline_description",
                "LanguageModelProvider.inline_description",
            )
        )
    if _is_bedrock_provider_path(relative_path):
        rules.append(
            (
                BEDROCK_MANTLE_USER_ERROR_SOURCES,
                "provider_model_error",
                "BedrockMantle.user_error",
            )
        )
    if relative_path == "crates/x_ai_subscribed/src/x_ai_subscribed.rs":
        rules.append(
            (
                X_AI_SUBSCRIBED_USER_ERROR_SOURCES,
                "provider_model_error",
                "SuperGrok.inference_forbidden",
            )
        )
    if _is_search_path(relative_path):
        rules.append(
            (
                SEARCH_PLACEHOLDER_SOURCES,
                "placeholder",
                "Search.placeholder",
            )
        )
    if _is_file_finder_path(relative_path):
        rules.append(
            (
                FILE_FINDER_PICKER_ACTION_SOURCES,
                "picker_action",
                "FileFinder.picker_action",
            )
        )
    if _is_text_finder_delegate_path(relative_path):
        rules.append(
            (
                TEXT_FINDER_PICKER_ACTION_SOURCES,
                "picker_action",
                "TextFinder.picker_action",
            )
        )
    if _is_picker_preview_path(relative_path):
        rules.append(
            (
                PICKER_PREVIEW_MESSAGE_SOURCES,
                "picker_preview_message",
                "PickerPreview.message",
            )
        )
    if _is_remote_servers_path(relative_path):
        rules.append(
            (
                REMOTE_SERVER_ACTION_SOURCES,
                "remote_server_action",
                "RemoteServer.action",
            )
        )
    if _is_editor_path(relative_path):
        rules.append(
            (
                EDITOR_BREAKPOINT_PLACEHOLDER_SOURCES,
                "placeholder",
                "Editor.breakpoint_placeholder",
            )
        )
    if _is_editor_bookmarks_path(relative_path):
        rules.append(
            (
                EDITOR_BOOKMARK_PLACEHOLDER_SOURCES,
                "placeholder",
                "Bookmarks.placeholder",
            )
        )
    if _is_workspace_security_modal_path(relative_path):
        rules.append(
            (
                WORKSPACE_SECURITY_TRUST_ERROR_SOURCES,
                "workspace_security_error",
                "SecurityModal.trust_scope_error",
            )
        )
    if _is_language_model_provider_path(relative_path):
        rules.append(
            (
                LANGUAGE_MODEL_PROVIDER_MODEL_ERROR_SOURCES,
                "provider_model_error",
                "Model::new_disabled",
            )
        )
    if _is_configure_context_server_modal_path(relative_path):
        rules.append(
            (
                CONFIGURE_CONTEXT_SERVER_MODAL_DESCRIPTION_SOURCES,
                "context_server_modal_description",
                "ConfigureContextServerModal.description",
            )
        )
        rules.append(
            (
                CONFIGURE_CONTEXT_SERVER_MODAL_TAB_SOURCES,
                "context_server_modal_tab",
                "ConfigureContextServerModal.tab",
            )
        )
        rules.append(
            (
                CONFIGURE_CONTEXT_SERVER_MODAL_ERROR_SOURCES,
                "context_server_modal_error",
                "ConfigureContextServerModal.error",
            )
        )
    if _is_agent_thread_import_path(relative_path):
        rules.append(
            (
                AGENT_THREAD_IMPORT_STATUS_SOURCES,
                "thread_import_status",
                "AgentImportStatus",
            )
        )
    if _is_rate_prediction_modal_path(relative_path):
        rules.append(
            (
                RATE_PREDICTION_STATUS_LABEL_SOURCES,
                "prediction_status_label",
                "RatePrediction.status_label",
            )
        )
        rules.append(
            (
                RATE_PREDICTION_TRIGGER_LABEL_SOURCES,
                "prediction_trigger_label",
                "RatePrediction.trigger_label",
            )
        )
        rules.append(
            (
                RATE_PREDICTION_VIEW_TAB_SOURCES,
                "tab_title",
                "RatePredictionView.name",
            )
        )
        rules.append(
            (
                RATE_PREDICTION_INLAY_HINT_SOURCES,
                "inlay_hint_label",
                "RatePrediction.inlay_hint_label",
            )
        )
        rules.append(
            (
                RATE_PREDICTION_MARKDOWN_SECTION_SOURCES,
                "markdown_section_heading",
                "RatePrediction.formatted_inputs",
            )
        )
    if _is_workspace_error_path(relative_path):
        rules.append(
            (
                WORKSPACE_ERROR_ACTION_SOURCES,
                "workspace_error_action",
                "WorkspaceError.action",
            )
        )
    if _is_picker_delegate_placeholder_path(relative_path):
        rules.append(
            (
                PICKER_DELEGATE_PLACEHOLDER_SOURCES,
                "placeholder",
                "PickerDelegate.placeholder_text",
            )
        )
    if _is_git_user_error_path(relative_path):
        rules.append((GIT_NOTIFY_ERROR_SOURCES, "notification_error", "git_user_error"))
    if _is_git_branch_picker_path(relative_path):
        rules.append(
            (
                GIT_BRANCH_PICKER_PROMPT_SOURCES,
                "prompt_message",
                "BranchPicker.force_delete_prompt",
            )
        )
    if _is_git_graph_path(relative_path):
        rules.append(
            (
                GIT_GRAPH_CHANGED_FILES_COUNT_SOURCES,
                "git_changed_files_count",
                "git_graph.changed_files_count",
            )
        )
        rules.append(
            (
                GIT_GRAPH_CHANGED_FILES_COUNT_FRAGMENT_SOURCES,
                "git_changed_files_count_fragment",
                "git_graph.changed_files_count",
            )
        )
    if _is_git_worktree_picker_path(relative_path):
        rules.append(
            (
                GIT_WORKTREE_PICKER_SECTION_SOURCES,
                "git_worktree_picker_section",
                "WorktreeEntry::SectionHeader",
            )
        )
        rules.append(
            (
                GIT_WORKTREE_PICKER_LABEL_SOURCES,
                "git_worktree_picker_label",
                "WorktreePicker.create_label",
            )
        )
        rules.append(
            (
                GIT_WORKTREE_PICKER_PROMPT_SOURCES,
                "prompt_message",
                "WorktreePicker.force_delete_prompt",
            )
        )
        rules.append(
            (
                GIT_WORKTREE_PICKER_DISABLED_REASON_SOURCES,
                "git_worktree_picker_disabled_reason",
                "WorktreePicker.disabled_reason",
            )
        )
    if _is_project_panel_path(relative_path):
        rules.append(
            (
                PROJECT_PANEL_VALIDATION_SOURCES,
                "project_panel_validation",
                "ProjectPanel.validation",
            )
        )
    if _is_collab_panel_path(relative_path):
        rules.append(
            (
                COLLAB_NOTIFICATION_SOURCES,
                "notification",
                "CollabPanel.notification",
            )
        )
    if _is_title_bar_collab_path(relative_path):
        rules.append(
            (
                CALL_QUALITY_LABEL_SOURCES,
                "call_quality_label",
                "ConnectionQuality.label",
            )
        )
    if _is_agent_config_options_path(relative_path):
        rules.append(
            (
                AGENT_CONFIG_OPTION_SEPARATOR_SOURCES,
                "picker_separator",
                "ConfigOptionPickerEntry::Separator",
            )
        )
    if _is_threads_archive_view_path(relative_path):
        rules.append(
            (
                THREADS_ARCHIVE_BUCKET_LABEL_SOURCES,
                "archive_bucket_label",
                "TimeBucket.label",
            )
        )
    if _is_profile_selector_path(relative_path):
        rules.append(
            (
                PROFILE_SELECTOR_DOCUMENTATION_SOURCES,
                "documentation_aside",
                "ProfilePickerDelegate.documentation",
            )
        )
    return rules


def _extract_text_for_keystroke_occurrences(
    source: str,
    relative_path: str,
) -> list[StringOccurrence]:
    if not _is_editor_header_path(relative_path):
        return []

    occurrences: list[StringOccurrence] = []
    byte_offset = 0
    pending_literals: list[tuple[str, int, int, int]] | None = None
    pending_depth = 0
    for line_index, line in enumerate(source.splitlines(keepends=True), start=1):
        if pending_literals is None:
            start = line.find("text_for_keystroke(")
            if start == -1:
                byte_offset += len(line.encode("utf-8"))
                continue
            pending_literals = []
            pending_depth = _paren_delta(line[start:])
            start_column = start
        else:
            start_column = 0

        for match in RUST_STRING_LITERAL_PATTERN.finditer(line, start_column):
            pending_literals.append(
                (
                    match.group(0),
                    line_index,
                    byte_offset + len(line[: match.start()].encode("utf-8")),
                    byte_offset + len(line[: match.end()].encode("utf-8")),
                )
            )
        if start_column == 0:
            pending_depth += _paren_delta(line)
        if pending_literals is not None and pending_depth <= 0:
            if pending_literals:
                raw, literal_line, start_byte, end_byte = pending_literals[0]
                occurrences.append(
                    StringOccurrence(
                        source=parse_rust_string_literal(raw),
                        file=relative_path,
                        line=literal_line,
                        call="text_for_keystroke",
                        kind="keystroke_label",
                        start_byte=start_byte,
                        end_byte=end_byte,
                    )
                )
            pending_literals = None
        byte_offset += len(line.encode("utf-8"))
    return occurrences


def _extract_prompt_error_detail_occurrences(
    source_bytes: bytes,
    relative_path: str,
) -> list[StringOccurrence]:
    parser = _rust_parser()
    tree = parser.parse(source_bytes)
    if tree is None:
        return []

    occurrences: list[StringOccurrence] = []
    for node in _walk(tree.root_node):
        if node.type != "call_expression":
            continue

        function_node = node.child_by_field_name("function")
        arguments_node = node.child_by_field_name("arguments")
        if function_node is None or arguments_node is None:
            continue

        call = _canonical_call(_node_text(source_bytes, function_node))
        if not _is_prompt_error_call(call):
            continue

        arguments = list(arguments_node.named_children)
        if len(arguments) < 4:
            continue

        for literal_node in _visible_literal_nodes(
            source_bytes,
            arguments[3],
            allow_expression_statement=True,
        ):
            literal = _node_text(source_bytes, literal_node)
            source = parse_rust_string_literal(literal)
            if source == "" or _is_placeholder_only_prompt_detail(source):
                continue
            occurrences.append(
                StringOccurrence(
                    source=source,
                    file=relative_path,
                    line=literal_node.start_point[0] + 1,
                    call=f"{_prompt_error_call_name(call)}.detail",
                    kind="error_detail",
                    start_byte=literal_node.start_byte,
                    end_byte=literal_node.end_byte,
                )
            )
    return occurrences


def _extract_binary_files_error_occurrences(
    source_bytes: bytes,
    relative_path: str,
) -> list[StringOccurrence]:
    if relative_path not in {
        "crates/project/src/git_store.rs",
        "crates/worktree/src/worktree.rs",
        "crates/language/src/buffer.rs",
    }:
        return []

    tree = _rust_parser().parse(source_bytes)
    if tree is None:
        return []

    occurrences: list[StringOccurrence] = []
    for node in _walk(tree.root_node):
        if node.type != "macro_invocation":
            continue
        macro = node.child_by_field_name("macro")
        if macro is None or _node_text(source_bytes, macro) != "anyhow::ensure":
            continue
        for literal_node in _walk(node):
            if literal_node.type != "string_literal":
                continue
            source = parse_rust_string_literal(_node_text(source_bytes, literal_node))
            if source not in BINARY_FILES_ERROR_SOURCES:
                continue
            occurrences.append(
                StringOccurrence(
                    source=source,
                    file=relative_path,
                    line=literal_node.start_point[0] + 1,
                    call="anyhow::ensure!",
                    kind="error_detail",
                    start_byte=literal_node.start_byte,
                    end_byte=literal_node.end_byte,
                )
            )
    return occurrences


def _is_placeholder_only_prompt_detail(source: str) -> bool:
    return re.fullmatch(r"\{[^{}]*\}", source.strip()) is not None


def _extract_settings_enum_variant_labels(source: str, relative_path: str) -> list[StringOccurrence]:
    if not _is_settings_content_path(relative_path):
        return []

    lines = source.splitlines(keepends=True)
    byte_offsets: list[int] = []
    byte_offset = 0
    for line in lines:
        byte_offsets.append(byte_offset)
        byte_offset += len(line.encode("utf-8"))

    occurrences: list[StringOccurrence] = []
    pending_item_attrs: list[tuple[int, str]] = []
    collecting_item_attr = False
    in_enum = False
    enum_depth = 0
    enum_mode: str | None = None
    pending_variant_attrs: list[tuple[int, str]] = []
    collecting_variant_attr = False

    for line_index, line in enumerate(lines, start=1):
        stripped = line.strip()

        if not in_enum:
            if collecting_item_attr:
                pending_item_attrs.append((line_index, line))
                if "]" in line:
                    collecting_item_attr = False
                continue
            if stripped.startswith("#["):
                pending_item_attrs.append((line_index, line))
                collecting_item_attr = "]" not in line
                continue

            enum_match = re.search(r"\bpub(?:\([^)]*\))?\s+enum\s+\w+\s*\{", line)
            if enum_match is not None:
                attrs = "".join(attr_line for _, attr_line in pending_item_attrs)
                if "strum_discriminants" in attrs and "VariantNames" in attrs:
                    in_enum = True
                    enum_mode = "discriminant"
                    enum_depth = _brace_delta(line)
                    pending_variant_attrs = []
                    collecting_variant_attr = False
                elif "strum::VariantNames" in attrs:
                    in_enum = True
                    enum_mode = "direct"
                    enum_depth = _brace_delta(line)
                    pending_variant_attrs = []
                    collecting_variant_attr = False
                pending_item_attrs = []
                continue

            if stripped and not stripped.startswith("///"):
                pending_item_attrs = []
            continue

        if collecting_variant_attr:
            pending_variant_attrs.append((line_index, line))
            if "]" in line:
                collecting_variant_attr = False
            enum_depth += _brace_delta(line)
            continue

        if enum_depth == 1:
            if stripped.startswith("#[") or stripped.startswith("///"):
                pending_variant_attrs.append((line_index, line))
                collecting_variant_attr = stripped.startswith("#[") and "]" not in line
                enum_depth += _brace_delta(line)
                continue
            if not stripped:
                enum_depth += _brace_delta(line)
                continue

            variant_match = re.match(r"\s*([A-Z][A-Za-z0-9_]*)\b", line)
            if variant_match is not None:
                occurrence = _settings_enum_variant_occurrence(
                    relative_path,
                    line,
                    line_index,
                    byte_offsets[line_index - 1],
                    variant_match,
                    pending_variant_attrs,
                    enum_mode,
                    byte_offsets,
                )
                if occurrence is not None:
                    occurrences.append(occurrence)
                pending_variant_attrs = []
            elif not stripped.startswith("//"):
                pending_variant_attrs = []

        enum_depth += _brace_delta(line)
        if enum_depth <= 0:
            in_enum = False
            enum_mode = None
            pending_variant_attrs = []
            collecting_variant_attr = False

    return occurrences


def _settings_enum_variant_occurrence(
    relative_path: str,
    line: str,
    line_index: int,
    line_byte_offset: int,
    variant_match: re.Match[str],
    pending_attrs: list[tuple[int, str]],
    enum_mode: str | None,
    byte_offsets: list[int],
) -> StringOccurrence | None:
    if enum_mode not in {"direct", "discriminant"}:
        return None

    explicit = _explicit_strum_variant_label(pending_attrs, enum_mode, byte_offsets)
    if explicit is not None:
        source, attr_line, start_byte, end_byte = explicit
        return StringOccurrence(
            source=source,
            file=relative_path,
            line=attr_line,
            call=_strum_variant_call(enum_mode),
            kind=_strum_variant_kind(enum_mode),
            start_byte=start_byte,
            end_byte=end_byte,
        )

    variant_name = variant_match.group(1)
    source = _title_case_identifier(variant_name)
    start_byte = line_byte_offset + len(line[: variant_match.start(1)].encode("utf-8"))
    end_byte = line_byte_offset + len(line[: variant_match.end(1)].encode("utf-8"))
    return StringOccurrence(
        source=source,
        file=relative_path,
        line=line_index,
        call=_strum_variant_call(enum_mode),
        kind=_strum_variant_kind(enum_mode),
        start_byte=start_byte,
        end_byte=end_byte,
    )


def _explicit_strum_variant_label(
    pending_attrs: list[tuple[int, str]],
    enum_mode: str,
    byte_offsets: list[int],
) -> tuple[str, int, int, int] | None:
    for line_index, line in pending_attrs:
        if enum_mode == "direct" and "strum(" not in line:
            continue
        if enum_mode == "direct" and "strum_discriminants" in line:
            continue
        if enum_mode == "discriminant" and "strum_discriminants" not in line:
            continue
        match = re.search(r'serialize\s*=\s*("(?:\\.|[^"\\])*")', line)
        if match is None:
            continue
        source = parse_rust_string_literal(match.group(1))
        start_byte = byte_offsets[line_index - 1] + len(line[: match.start(1)].encode("utf-8"))
        end_byte = byte_offsets[line_index - 1] + len(line[: match.end(1)].encode("utf-8"))
        return source, line_index, start_byte, end_byte
    return None


def _strum_variant_call(enum_mode: str) -> str:
    if enum_mode == "discriminant":
        return "strum::EnumDiscriminants"
    return "strum::VariantNames"


def _strum_variant_kind(enum_mode: str) -> str:
    if enum_mode == "discriminant":
        return "settings_enum_discriminant_label"
    return "settings_enum_variant_label"


def _title_case_identifier(identifier: str) -> str:
    return " ".join(_capitalize_title_word(word) for word in _heck_title_words(identifier))


def _heck_title_words(identifier: str) -> list[str]:
    words: list[str] = []
    for segment in _alphanumeric_segments(identifier):
        start = 0
        mode = "boundary"
        chars = list(segment)
        for index, char in enumerate(chars):
            if index + 1 >= len(chars):
                if start < len(segment):
                    words.append(segment[start:])
                break

            next_char = chars[index + 1]
            next_mode = (
                "lowercase"
                if char.islower()
                else "uppercase"
                if char.isupper()
                else mode
            )
            if next_mode == "lowercase" and next_char.isupper():
                words.append(segment[start : index + 1])
                start = index + 1
                mode = "boundary"
            elif mode == "uppercase" and char.isupper() and next_char.islower():
                if start < index:
                    words.append(segment[start:index])
                start = index
                mode = "boundary"
            else:
                mode = next_mode
    return words


def _alphanumeric_segments(identifier: str) -> list[str]:
    segments: list[str] = []
    current: list[str] = []
    for char in identifier:
        if char.isalnum():
            current.append(char)
        elif current:
            segments.append("".join(current))
            current = []
    if current:
        segments.append("".join(current))
    return segments


def _capitalize_title_word(word: str) -> str:
    if not word:
        return word
    return word[0].upper() + word[1:].lower()


def _brace_delta(line: str) -> int:
    return line.count("{") - line.count("}")


def _extract_action_doc_comments(source: str, relative_path: str) -> list[StringOccurrence]:
    candidates: list[StringOccurrence] = []
    byte_offset = 0
    in_actions_macro = False
    actions_macro_depth = 0
    pending_docs: list[StringOccurrence] = []
    pending_has_action_derive = False
    pending_no_register = False

    def clear_pending_action_item() -> None:
        nonlocal pending_docs, pending_has_action_derive, pending_no_register
        pending_docs = []
        pending_has_action_derive = False
        pending_no_register = False

    for line_index, line in enumerate(source.splitlines(keepends=True), start=1):
        stripped = line.lstrip()
        doc_occurrence = _action_doc_comment_for_line(
            line,
            byte_offset,
            line_index,
            relative_path,
        )

        if in_actions_macro and doc_occurrence is not None:
            candidates.append(doc_occurrence)

        if doc_occurrence is not None:
            pending_docs.append(doc_occurrence)
        elif stripped.startswith("#["):
            if DERIVE_ACTION_PATTERN.search(line):
                pending_has_action_derive = True
            if ACTION_NO_REGISTER_PATTERN.search(line):
                pending_no_register = True
        else:
            if ACTION_ITEM_PATTERN.match(line):
                if pending_has_action_derive and not pending_no_register:
                    candidates.extend(pending_docs)
                clear_pending_action_item()
            elif not stripped:
                clear_pending_action_item()
            else:
                clear_pending_action_item()

        if not stripped.startswith("//"):
            if not in_actions_macro and ACTIONS_MACRO_START_PATTERN.search(line):
                in_actions_macro = True
                actions_macro_depth = _paren_delta(line)
            elif in_actions_macro:
                actions_macro_depth += _paren_delta(line)

            if in_actions_macro and actions_macro_depth <= 0:
                in_actions_macro = False

        byte_offset += len(line.encode("utf-8"))

    return candidates


def _action_doc_comment_for_line(
    line: str,
    byte_offset: int,
    line_index: int,
    relative_path: str,
) -> StringOccurrence | None:
    match = ACTION_DOC_COMMENT_PATTERN.match(line)
    if match is None:
        return None
    raw_value = match.group(1).strip()
    start_byte = byte_offset + len(line[: match.start(1)].encode("utf-8"))
    end_byte = byte_offset + len(line[: match.end(1)].encode("utf-8"))
    return StringOccurrence(
        source=raw_value,
        file=relative_path,
        line=line_index,
        call="action_doc_comment",
        kind="action_description",
        start_byte=start_byte,
        end_byte=end_byte,
    )


def _paren_delta(line: str) -> int:
    return line.count("(") - line.count(")")


def _is_non_doc_comment_line(line: str, relative_path: str) -> bool:
    stripped = line.lstrip()
    if not stripped.startswith("//"):
        return False
    return not _is_settings_content_path(relative_path)


def _occurrences_for_line_pattern(
    pattern: LinePattern,
    line: str,
    byte_offset: int,
    line_index: int,
    relative_path: str,
) -> list[StringOccurrence]:
    occurrences: list[StringOccurrence] = []
    for match in pattern.pattern.finditer(line):
        raw_value = match.group(pattern.value_group)
        start_byte = byte_offset + len(line[: match.start(pattern.value_group)].encode("utf-8"))
        end_byte = byte_offset + len(line[: match.end(pattern.value_group)].encode("utf-8"))
        source = parse_rust_string_literal(raw_value) if pattern.rust_literal else raw_value.strip()
        occurrences.append(
            StringOccurrence(
                source=source,
                file=relative_path,
                line=line_index,
                call=pattern.call,
                kind=pattern.kind,
                start_byte=start_byte,
                end_byte=end_byte,
            )
        )
    return occurrences


def _line_patterns_for_path(
    relative_path: str,
    line: str,
    in_announcement_bullets: bool,
) -> tuple[LinePattern, ...]:
    patterns: list[LinePattern] = list(LINE_PATTERNS)
    if _is_tool_permissions_setup_path(relative_path):
        patterns.extend(TOOL_PERMISSION_SETUP_LINE_PATTERNS)
    if _is_settings_ui_path(relative_path):
        patterns.extend(SETTINGS_UI_LINE_PATTERNS)
    if _is_settings_ui_root_path(relative_path):
        patterns.extend(SETTINGS_UI_ROOT_LINE_PATTERNS)
    if _is_settings_content_path(relative_path):
        patterns.extend(SETTINGS_CONTENT_LINE_PATTERNS)
    if _is_announcement_path(relative_path):
        patterns.extend(ANNOUNCEMENT_LINE_PATTERNS)
        if in_announcement_bullets:
            patterns.extend(ANNOUNCEMENT_BULLET_LINE_PATTERNS)
    if _is_alert_modal_path(relative_path):
        patterns.extend(ALERT_MODAL_LINE_PATTERNS)
    if _is_repl_notebook_ui_path(relative_path):
        patterns.extend(REPL_NOTEBOOK_UI_LINE_PATTERNS)
    if _is_title_bar_path(relative_path):
        patterns.extend(TITLE_BAR_LINE_PATTERNS)
    if _is_title_bar_update_version_path(relative_path):
        patterns.extend(TITLE_BAR_UPDATE_VERSION_LINE_PATTERNS)
    if _is_copilot_sign_in_path(relative_path):
        patterns.extend(COPILOT_SIGN_IN_LINE_PATTERNS)
    if _is_workspace_welcome_path(relative_path):
        patterns.extend(WORKSPACE_WELCOME_LINE_PATTERNS)
    if _is_outline_panel_path(relative_path):
        patterns.extend(OUTLINE_PANEL_LINE_PATTERNS)
    if _is_app_menus_path(relative_path):
        patterns.extend(APP_MENU_LINE_PATTERNS)
    if _is_git_panel_path(relative_path):
        patterns.extend(GIT_PANEL_LINE_PATTERNS)
    if _is_project_panel_path(relative_path):
        patterns.extend(PROJECT_PANEL_LINE_PATTERNS)
    if _is_collab_panel_path(relative_path):
        patterns.extend(COLLAB_PANEL_LINE_PATTERNS)
    if _is_agent_model_selector_path(relative_path):
        patterns.extend(AGENT_MODEL_SELECTOR_LINE_PATTERNS)
    if _is_agent_manage_profiles_modal_path(relative_path):
        patterns.extend(AGENT_MANAGE_PROFILES_MODAL_LINE_PATTERNS)
    if _is_git_blame_or_commit_tooltip_path(relative_path):
        patterns.extend(GIT_COMMIT_TOOLTIP_LINE_PATTERNS)
    if _is_git_branch_picker_path(relative_path):
        patterns.extend(GIT_BRANCH_PICKER_LINE_PATTERNS)
    if _is_git_picker_path(relative_path):
        patterns.extend(GIT_PICKER_LINE_PATTERNS)
    if _is_git_remote_output_path(relative_path):
        patterns.extend(GIT_REMOTE_OUTPUT_LINE_PATTERNS)
    if _is_git_text_diff_view_path(relative_path):
        patterns.extend(GIT_TEXT_DIFF_VIEW_LINE_PATTERNS)
    if _is_git_worktree_picker_path(relative_path):
        patterns.extend(GIT_WORKTREE_PICKER_LINE_PATTERNS)
    if _is_activity_indicator_path(relative_path):
        patterns.extend(ACTIVITY_INDICATOR_LINE_PATTERNS)
    if _is_language_selector_path(relative_path):
        patterns.extend(LANGUAGE_SELECTOR_LINE_PATTERNS)
    if _is_tab_context_menu_path(relative_path):
        patterns.extend(TAB_CONTEXT_MENU_LINE_PATTERNS)
    if _is_lsp_button_path(relative_path):
        patterns.extend(LSP_BUTTON_LINE_PATTERNS)
    if _is_inline_prompt_editor_path(relative_path):
        patterns.extend(INLINE_PROMPT_EDITOR_LINE_PATTERNS)
    if _is_editor_path(relative_path):
        patterns.extend(EDITOR_GUTTER_TOOLTIP_LINE_PATTERNS)
    if _is_keymap_editor_path(relative_path):
        patterns.extend(KEYMAP_EDITOR_LINE_PATTERNS)
    if _is_rust_language_path(relative_path):
        patterns.extend(RUST_LANGUAGE_LINE_PATTERNS)
    if _is_cloud_provider_path(relative_path):
        patterns.extend(CLOUD_PROVIDER_LINE_PATTERNS)
    if _is_language_model_provider_path(relative_path):
        patterns.extend(LANGUAGE_MODEL_PROVIDER_LINE_PATTERNS)
    if _is_language_model_registry_path(relative_path):
        patterns.extend(LANGUAGE_MODEL_REGISTRY_LINE_PATTERNS)
    if _is_debugger_breakpoint_list_path(relative_path):
        patterns.extend(DEBUGGER_BREAKPOINT_LIST_LINE_PATTERNS)
    if _is_lsp_log_view_path(relative_path):
        patterns.extend(LSP_LOG_VIEW_LINE_PATTERNS)
    if _is_workspace_multi_workspace_path(relative_path):
        patterns.extend(WORKSPACE_MULTI_WORKSPACE_LINE_PATTERNS)
    if _is_workspace_pane_path(relative_path):
        patterns.extend(WORKSPACE_PANE_LINE_PATTERNS)
    if _is_sidebar_path(relative_path):
        patterns.extend(SIDEBAR_LINE_PATTERNS)
    if _is_zed_move_to_applications_path(relative_path):
        patterns.extend(ZED_MOVE_TO_APPLICATIONS_LINE_PATTERNS)
    if _is_agent_entry_view_state_path(relative_path):
        patterns.extend(AGENT_ENTRY_VIEW_STATE_LINE_PATTERNS)
    if _is_agent_thread_view_path(relative_path):
        patterns.extend(AGENT_THREAD_VIEW_LINE_PATTERNS)
    if _is_agent_thread_path(relative_path):
        patterns.extend(AGENT_THREAD_LINE_PATTERNS)
    if _is_agent_elicitation_path(relative_path):
        patterns.extend(AGENT_ELICITATION_LINE_PATTERNS)
    if _is_agent_skill_load_error_path(relative_path):
        patterns.extend(AGENT_SKILL_LOAD_ERROR_LINE_PATTERNS)
    if _is_debugger_dap_log_path(relative_path):
        patterns.extend(DEBUGGER_DAP_LOG_LINE_PATTERNS)
    if _is_debugger_new_process_modal_path(relative_path):
        patterns.extend(DEBUGGER_NEW_PROCESS_MODE_LINE_PATTERNS)
    if "Self::new" in line and "IconName::" in line:
        patterns.extend(ICON_LABEL_LINE_PATTERNS)
    return tuple(patterns)


def _pending_multiline_pattern_for_line(line: str, relative_path: str) -> LinePattern | None:
    starts = list(MULTILINE_CALL_STARTS)
    if _is_tool_permissions_setup_path(relative_path):
        starts.extend(TOOL_PERMISSION_SETUP_MULTILINE_STARTS)
    if _is_copilot_sign_in_path(relative_path):
        starts.extend(COPILOT_SIGN_IN_MULTILINE_STARTS)
    if _is_rust_language_path(relative_path):
        starts.extend(RUST_LANGUAGE_MULTILINE_STARTS)
    if _is_git_panel_path(relative_path):
        starts.extend(GIT_PANEL_MULTILINE_STARTS)
    if _is_keymap_editor_path(relative_path):
        starts.extend(KEYMAP_EDITOR_MULTILINE_STARTS)
    if _is_agent_diff_path(relative_path):
        starts.extend(AGENT_DIFF_MULTILINE_STARTS)
    for start_pattern, call, kind in starts:
        if start_pattern.search(line):
            return LinePattern(
                re.compile(r'^\s*("(?:\\.|[^"\\])*")'),
                call,
                kind,
                1,
            )
    return None


def _is_settings_ui_path(relative_path: str) -> bool:
    return relative_path.startswith("crates/settings_ui/src/")


def _is_sandbox_settings_page_path(relative_path: str) -> bool:
    return relative_path == "crates/settings_ui/src/pages/sandbox_settings.rs"


def _is_llm_providers_page_path(relative_path: str) -> bool:
    return relative_path == "crates/settings_ui/src/pages/llm_providers_page.rs"


def _is_tool_permissions_setup_path(relative_path: str) -> bool:
    return relative_path == "crates/settings_ui/src/pages/tool_permissions_setup.rs"


def _is_skill_creator_page_path(relative_path: str) -> bool:
    return relative_path == "crates/settings_ui/src/pages/skill_creator.rs"


def _is_settings_ui_root_path(relative_path: str) -> bool:
    return relative_path == "crates/settings_ui/src/settings_ui.rs"


def _is_settings_content_path(relative_path: str) -> bool:
    return relative_path.startswith("crates/settings_content/src/")


def _is_announcement_path(relative_path: str) -> bool:
    return relative_path in {
        "crates/auto_update_ui/src/auto_update_ui.rs",
        "crates/ui/src/components/notification/announcement_toast.rs",
    }


def _is_alert_modal_path(relative_path: str) -> bool:
    return relative_path == "crates/ui/src/components/notification/alert_modal.rs"


def _is_repl_notebook_ui_path(relative_path: str) -> bool:
    return relative_path == "crates/repl/src/notebook/notebook_ui.rs"


def _is_skills_illustration_path(relative_path: str) -> bool:
    return relative_path == "crates/ui/src/components/ai/skills_illustration.rs"


def _is_agent_conversation_view_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/conversation_view.rs"


def _is_agent_panel_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/agent_panel.rs"


def _is_agent_config_options_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/config_options.rs"


def _is_agent_ui_root_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/agent_ui.rs"


def _is_agent_thread_view_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/conversation_view/thread_view.rs"


def _is_agent_completion_provider_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/completion_provider.rs"


def _is_agent_elicitation_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/conversation_view/elicitation.rs"


def _is_sandbox_status_tooltip_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/ui/sandbox_status_tooltip.rs"


def _is_thread_search_bar_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/conversation_view/thread_search_bar.rs"


def _is_agent_thread_import_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/thread_import.rs"


def _is_add_llm_provider_modal_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/agent_configuration/add_llm_provider_modal.rs"


def _is_configure_context_server_modal_path(relative_path: str) -> bool:
    return (
        relative_path
        == "crates/agent_ui/src/agent_configuration/configure_context_server_modal.rs"
    )


def _is_agent_model_selector_path(relative_path: str) -> bool:
    return relative_path in {
        "crates/language_model_selector/src/language_model_selector.rs",
        "crates/agent_ui/src/model_selector.rs",
    }


def _is_agent_manage_profiles_modal_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/agent_configuration/manage_profiles_modal.rs"


def _is_profile_selector_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/profile_selector.rs"


def _is_threads_archive_view_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/threads_archive_view.rs"


def _is_zed_root_path(relative_path: str) -> bool:
    return relative_path == "crates/zed/src/zed.rs"


def _is_zed_move_to_applications_path(relative_path: str) -> bool:
    return relative_path == "crates/zed/src/zed/move_to_applications.rs"


def _is_editor_code_context_menus_path(relative_path: str) -> bool:
    return relative_path == "crates/editor/src/code_context_menus.rs"


def _is_editor_header_path(relative_path: str) -> bool:
    return relative_path == "crates/editor/src/element/header.rs"


def _is_time_format_path(relative_path: str) -> bool:
    return relative_path == "crates/time_format/src/time_format.rs"


def _is_title_bar_path(relative_path: str) -> bool:
    return relative_path == "crates/title_bar/src/title_bar.rs"


def _is_title_bar_update_version_path(relative_path: str) -> bool:
    return relative_path == "crates/title_bar/src/update_version.rs"


def _is_title_bar_collab_path(relative_path: str) -> bool:
    return relative_path == "crates/title_bar/src/collab.rs"


def _is_activity_indicator_path(relative_path: str) -> bool:
    return relative_path == "crates/activity_indicator/src/activity_indicator.rs"


def _is_copilot_sign_in_path(relative_path: str) -> bool:
    return relative_path == "crates/copilot_ui/src/sign_in.rs"


def _is_workspace_welcome_path(relative_path: str) -> bool:
    return relative_path == "crates/workspace/src/welcome.rs"


def _is_outline_panel_path(relative_path: str) -> bool:
    return relative_path == "crates/outline_panel/src/outline_panel.rs"


def _is_app_menus_path(relative_path: str) -> bool:
    return relative_path == "crates/zed/src/zed/app_menus.rs"


def _is_workspace_pane_path(relative_path: str) -> bool:
    return relative_path == "crates/workspace/src/pane.rs"


def _is_sidebar_path(relative_path: str) -> bool:
    return relative_path == "crates/sidebar/src/sidebar.rs"


def _is_workspace_multi_workspace_path(relative_path: str) -> bool:
    return relative_path == "crates/workspace/src/multi_workspace.rs"


def _is_workspace_error_path(relative_path: str) -> bool:
    return relative_path == "crates/workspace/src/workspace_error.rs"


def _is_project_panel_path(relative_path: str) -> bool:
    return relative_path == "crates/project_panel/src/project_panel.rs"


def _is_remote_servers_path(relative_path: str) -> bool:
    return relative_path == "crates/recent_projects/src/remote_servers.rs"


def _is_collab_panel_path(relative_path: str) -> bool:
    return relative_path == "crates/collab_ui/src/collab_panel.rs"


def _is_search_path(relative_path: str) -> bool:
    return relative_path == "crates/search/src/search.rs"


def _is_file_finder_path(relative_path: str) -> bool:
    return relative_path == "crates/file_finder/src/file_finder.rs"


def _is_text_finder_delegate_path(relative_path: str) -> bool:
    return relative_path == "crates/search/src/text_finder/delegate.rs"


def _is_picker_preview_path(relative_path: str) -> bool:
    return relative_path == "crates/picker/src/preview.rs"


def _is_editor_path(relative_path: str) -> bool:
    return relative_path == "crates/editor/src/editor.rs"


def _is_editor_bookmarks_path(relative_path: str) -> bool:
    return relative_path == "crates/editor/src/bookmarks.rs"


def _is_workspace_security_modal_path(relative_path: str) -> bool:
    return relative_path == "crates/workspace/src/security_modal.rs"


def _is_ui_utils_path(relative_path: str) -> bool:
    return relative_path == "crates/ui/src/utils.rs"


def _is_agent_entry_view_state_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/entry_view_state.rs"


def _is_agent_tool_path(relative_path: str) -> bool:
    return relative_path.startswith("crates/agent/src/tools/")


def _is_agent_permission_options_path(relative_path: str) -> bool:
    return relative_path in {
        "crates/agent/src/thread.rs",
        "crates/agent/src/tools/tool_permissions.rs",
    }


def _is_agent_thread_path(relative_path: str) -> bool:
    return relative_path == "crates/agent/src/thread.rs"


def _is_agent_tool_permissions_path(relative_path: str) -> bool:
    return relative_path == "crates/agent/src/tools/tool_permissions.rs"


def _is_terminal_tool_path(relative_path: str) -> bool:
    return relative_path == "crates/agent/src/tools/terminal_tool.rs"


def _is_agent_draft_prompt_store_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/draft_prompt_store.rs"


def _is_agent_skill_load_error_path(relative_path: str) -> bool:
    return relative_path in {
        "crates/agent/src/agent.rs",
        "crates/agent_skills/agent_skills.rs",
    }


def _is_agent_skills_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_skills/agent_skills.rs"


def _is_update_title_tool_path(relative_path: str) -> bool:
    return relative_path == "crates/agent/src/tools/update_title_tool.rs"


def _is_debugger_dap_log_path(relative_path: str) -> bool:
    return relative_path == "crates/debugger_tools/src/dap_log.rs"


def _is_debugger_new_process_modal_path(relative_path: str) -> bool:
    return relative_path == "crates/debugger_ui/src/new_process_modal.rs"


def _is_debugger_breakpoint_list_path(relative_path: str) -> bool:
    return relative_path == "crates/debugger_ui/src/session/running/breakpoint_list.rs"


def _is_picker_delegate_placeholder_path(relative_path: str) -> bool:
    return relative_path in {
        "crates/debugger_ui/src/attach_modal.rs",
        "crates/tasks_ui/src/modal.rs",
    }


def _is_git_panel_path(relative_path: str) -> bool:
    return relative_path == "crates/git_ui/src/git_panel.rs"


def _is_git_commit_view_path(relative_path: str) -> bool:
    return relative_path == "crates/git_ui/src/commit_view.rs"


def _is_git_branch_diff_path(relative_path: str) -> bool:
    return relative_path == "crates/git_ui/src/branch_diff.rs"


def _is_tabular_data_preview_settings_path(relative_path: str) -> bool:
    return relative_path == "crates/tabular_data_preview/src/renderer/settings.rs"


def _is_git_graph_path(relative_path: str) -> bool:
    return relative_path == "crates/git_ui/src/git_graph.rs"


def _is_git_user_error_path(relative_path: str) -> bool:
    return relative_path in {
        "crates/agent_ui/src/message_editor.rs",
        "crates/git_ui/src/branch_picker.rs",
        "crates/git_ui/src/git_panel.rs",
        "crates/git_ui/src/project_diff.rs",
        "crates/git_ui/src/solo_diff_view.rs",
    }


def _is_git_blame_or_commit_tooltip_path(relative_path: str) -> bool:
    return relative_path in {
        "crates/git_ui/src/blame_ui.rs",
        "crates/git_ui/src/commit_tooltip.rs",
    }


def _is_git_branch_picker_path(relative_path: str) -> bool:
    return relative_path == "crates/git_ui/src/branch_picker.rs"


def _is_git_picker_path(relative_path: str) -> bool:
    return relative_path == "crates/git_ui/src/git_picker.rs"


def _is_git_remote_output_path(relative_path: str) -> bool:
    return relative_path == "crates/git_ui/src/remote_output.rs"


def _is_git_worktree_picker_path(relative_path: str) -> bool:
    return relative_path == "crates/git_ui_core/src/worktree_picker.rs"


def _is_git_multi_diff_view_path(relative_path: str) -> bool:
    return relative_path == "crates/git_ui/src/multi_diff_view.rs"


def _is_git_text_diff_view_path(relative_path: str) -> bool:
    return relative_path == "crates/git_ui/src/text_diff_view.rs"


def _is_git_diff_multibuffer_caller_path(relative_path: str) -> bool:
    return relative_path in {
        "crates/git_ui/src/branch_diff.rs",
        "crates/git_ui/src/project_diff.rs",
        "crates/git_ui/src/staged_diff.rs",
        "crates/git_ui/src/unstaged_diff.rs",
    }


def _is_git_staged_or_unstaged_diff_path(relative_path: str) -> bool:
    return relative_path in {
        "crates/git_ui/src/staged_diff.rs",
        "crates/git_ui/src/unstaged_diff.rs",
    }


def _is_rate_prediction_modal_path(relative_path: str) -> bool:
    return relative_path == "crates/edit_prediction_ui/src/rate_prediction_modal.rs"


def _is_language_selector_path(relative_path: str) -> bool:
    return relative_path == "crates/language_selector/src/language_selector.rs"


def _is_tab_context_menu_path(relative_path: str) -> bool:
    return relative_path in (
        "crates/editor/src/items.rs",
        "crates/terminal_view/src/terminal_view.rs",
    )


def _is_lsp_button_path(relative_path: str) -> bool:
    return relative_path == "crates/language_tools/src/lsp_button.rs"


def _is_inline_prompt_editor_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/inline_prompt_editor.rs"


def _is_keymap_editor_path(relative_path: str) -> bool:
    return relative_path == "crates/keymap_editor/src/keymap_editor.rs"


def _is_rust_language_path(relative_path: str) -> bool:
    return relative_path == "crates/languages/src/rust.rs"


def _is_language_model_provider_path(relative_path: str) -> bool:
    return relative_path.startswith("crates/language_models/src/provider/")


def _is_cloud_provider_path(relative_path: str) -> bool:
    return relative_path == "crates/language_models/src/provider/cloud.rs"


def _is_bedrock_provider_path(relative_path: str) -> bool:
    return relative_path == "crates/language_models/src/provider/bedrock.rs"


def _is_context_server_store_path(relative_path: str) -> bool:
    return relative_path == "crates/project/src/context_server_store.rs"


def _is_language_model_registry_path(relative_path: str) -> bool:
    return relative_path == "crates/language_model/src/registry.rs"


def _is_lsp_log_view_path(relative_path: str) -> bool:
    return relative_path == "crates/language_tools/src/lsp_log_view.rs"


def _is_agent_diff_path(relative_path: str) -> bool:
    return relative_path == "crates/agent_ui/src/agent_diff.rs"


ACTION_DOC_COMMENT_PATTERN = re.compile(r"^\s*///\s+(.+\S)\s*$")
ACTIONS_MACRO_START_PATTERN = re.compile(r"\bactions!\s*\(")
DERIVE_ACTION_PATTERN = re.compile(r"\bderive\s*\([^)]*\bAction\b")
ACTION_NO_REGISTER_PATTERN = re.compile(r"\bno_register\b")
ACTION_ITEM_PATTERN = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:struct|enum)\s+\w+\b")

LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(
            r'ReasoningEffort::(?!None\b)\w+\s*=>\s*\(\s*("(?:\\.|[^"\\])*")\s*,\s*"(?:\\.|[^"\\])*"\s*\)'
        ),
        "reasoning_effort_display",
        "language_model_effort_label",
        1,
    ),
    LinePattern(
        re.compile(r'\bMenuItem::action\s*\(\s*("(?:\\.|[^"\\])*")'),
        "MenuItem::action",
        "menu_item",
        1,
    ),
    LinePattern(
        re.compile(r'\bMenuItem::os_action\s*\(\s*("(?:\\.|[^"\\])*")'),
        "MenuItem::os_action",
        "menu_item",
        1,
    ),
    LinePattern(
        re.compile(r'\bMenu::new\s*\(\s*("(?:\\.|[^"\\])*")'),
        "Menu::new",
        "menu",
        1,
    ),
    LinePattern(
        re.compile(r'\bContextMenuEntry::new\s*\(\s*("(?:\\.|[^"\\])*")'),
        "ContextMenuEntry::new",
        "context_menu_entry",
        1,
    ),
    LinePattern(
        re.compile(r'\bConfiguredApiCard::new\s*\(\s*[^,\n]+,\s*("(?:\\.|[^"\\])*")'),
        "ConfiguredApiCard::new",
        "configured_api_card_label",
        1,
    ),
    LinePattern(
        re.compile(r'\bDropdownMenu::new\s*\(\s*[^,\n]+,\s*("(?:\\.|[^"\\])*")'),
        "DropdownMenu::new",
        "dropdown_label",
        1,
    ),
    LinePattern(
        re.compile(r'\bLabel::new\s*\(\s*("(?:\\.|[^"\\])*")'),
        "Label::new",
        "label",
        1,
    ),
    LinePattern(
        re.compile(r'\bButton::new\s*\(\s*(?:\([^)\n]*\)|[^,\n]+),\s*("(?:\\.|[^"\\])*")'),
        "Button::new",
        "button",
        1,
    ),
    LinePattern(
        re.compile(r'\bButtonLink::new\s*\(\s*("(?:\\.|[^"\\])*")'),
        "ButtonLink::new",
        "button_link",
        1,
    ),
    LinePattern(
        re.compile(r'\bHeadline::new\s*\(\s*("(?:\\.|[^"\\])*")'),
        "Headline::new",
        "headline",
        1,
    ),
    LinePattern(
        re.compile(r'\bTooltip::text\s*\(\s*("(?:\\.|[^"\\])*")'),
        "Tooltip::text",
        "tooltip",
        1,
    ),
    LinePattern(
        re.compile(r'\bTooltip::simple\s*\(\s*("(?:\\.|[^"\\])*")'),
        "Tooltip::simple",
        "tooltip",
        1,
    ),
    LinePattern(
        re.compile(r'\bTooltip::new\s*\(\s*("(?:\\.|[^"\\])*")'),
        "Tooltip::new",
        "tooltip",
        1,
    ),
    LinePattern(
        re.compile(r'\bTooltip::for_action(?:_in)?\s*\(\s*("(?:\\.|[^"\\])*")'),
        "Tooltip::for_action",
        "tooltip",
        1,
    ),
    LinePattern(
        re.compile(r'\bTooltip::for_action_title(?:_in)?\s*\(\s*("(?:\\.|[^"\\])*")'),
        "Tooltip::for_action_title",
        "tooltip",
        1,
    ),
    LinePattern(
        re.compile(r'\bToast::new\s*\(\s*[^,\n]+,\s*("(?:\\.|[^"\\])*")'),
        "Toast::new",
        "toast",
        1,
    ),
    LinePattern(
        re.compile(r'\bStatusToast::new\s*\(\s*("(?:\\.|[^"\\])*")'),
        "StatusToast::new",
        "status_toast",
        1,
    ),
    LinePattern(
        re.compile(r'\bMessageNotification::new\s*\(\s*("(?:\\.|[^"\\])*")'),
        "MessageNotification::new",
        "notification",
        1,
    ),
    LinePattern(
        re.compile(r'\bErrorMessagePrompt::new\s*\(\s*("(?:\\.|[^"\\])*")'),
        "ErrorMessagePrompt::new",
        "error_prompt",
        1,
    ),
    LinePattern(
        re.compile(r'\bLoadingLabel::new\s*\(\s*("(?:\\.|[^"\\])*")'),
        "LoadingLabel::new",
        "loading_label",
        1,
    ),
    LinePattern(
        re.compile(r'\bcopilot_toast\s*\(\s*Some\(\s*("(?:\\.|[^"\\])*")'),
        "copilot_toast",
        "toast",
        1,
    ),
    LinePattern(
        re.compile(r'\bSectionHeader::new\s*\(\s*("(?:\\.|[^"\\])*")'),
        "SectionHeader::new",
        "section_header",
        1,
    ),
    LinePattern(
        re.compile(r'\bSettingsSectionHeader::new\s*\(\s*("(?:\\.|[^"\\])*")'),
        "SettingsSectionHeader::new",
        "settings_section_header",
        1,
    ),
    LinePattern(
        re.compile(r'\bSettingsPageItem::SectionHeader\s*\(\s*("(?:\\.|[^"\\])*")'),
        "SettingsPageItem::SectionHeader",
        "settings_section_header",
        1,
    ),
    LinePattern(
        re.compile(r'\bListBulletItem::new\s*\(\s*("(?:\\.|[^"\\])*")'),
        "ListBulletItem::new",
        "list_bullet_item",
        1,
    ),
    LinePattern(
        re.compile(r'\bProfileModalHeader::new\s*\(\s*("(?:\\.|[^"\\])*")'),
        "ProfileModalHeader::new",
        "modal_header",
        1,
    ),
    LinePattern(
        re.compile(r'\.set_placeholder_text\s*\(\s*("(?:\\.|[^"\\])*")'),
        "set_placeholder_text",
        "placeholder",
        1,
    ),
    LinePattern(
        re.compile(r'\.tooltip_label\s*\(\s*("(?:\\.|[^"\\])*")'),
        "tooltip_label",
        "tooltip",
        1,
    ),
    LinePattern(
        re.compile(r'\.headline\s*\(\s*("(?:\\.|[^"\\])*")'),
        "headline",
        "headline",
        1,
    ),
    LinePattern(
        re.compile(r'\bmenu(?:\.[A-Za-z_][A-Za-z0-9_]*\([^)]*\))*\.header\s*\(\s*("(?:\\.|[^"\\])*")'),
        "header",
        "context_menu_header",
        1,
    ),
    LinePattern(
        re.compile(r'\.button_label\s*\(\s*("(?:\\.|[^"\\])*")'),
        "button_label",
        "button_label",
        1,
    ),
    LinePattern(
        re.compile(r'\.with_link_button\s*\(\s*("(?:\\.|[^"\\])*")(?:\.to_string\(\))?'),
        "with_link_button",
        "link_button",
        1,
    ),
    LinePattern(
        re.compile(r'\.primary_message\s*\(\s*("(?:\\.|[^"\\])*")'),
        "primary_message",
        "notification_message",
        1,
    ),
    LinePattern(
        re.compile(r'\.secondary_message\s*\(\s*("(?:\\.|[^"\\])*")'),
        "secondary_message",
        "notification_message",
        1,
    ),
    LinePattern(
        re.compile(r'\.label\s*\(\s*("(?:\\.|[^"\\])*")'),
        "label",
        "label",
        1,
    ),
    LinePattern(
        re.compile(r'\.child\s*\(\s*("(?:\\.|[^"\\])*")'),
        "child",
        "child_text",
        1,
    ),
    LinePattern(
        re.compile(r'\.entry\s*\(\s*("(?:\\.|[^"\\])*")'),
        "entry",
        "context_menu_entry",
        1,
    ),
    LinePattern(
        re.compile(r'\.action\s*\(\s*("(?:\\.|[^"\\])*")'),
        "action",
        "context_menu_action",
        1,
    ),
    LinePattern(
        re.compile(r'\.heading\s*\(\s*("(?:\\.|[^"\\])*")'),
        "heading",
        "announcement_heading",
        1,
    ),
)

MULTILINE_CALL_STARTS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (
        re.compile(r'\bMenuItem::action\s*\(\s*$'),
        "MenuItem::action",
        "menu_item",
    ),
    (
        re.compile(r'\bMenuItem::os_action\s*\(\s*$'),
        "MenuItem::os_action",
        "menu_item",
    ),
    (
        re.compile(r'\bContextMenuEntry::new\s*\(\s*$'),
        "ContextMenuEntry::new",
        "context_menu_entry",
    ),
    (
        re.compile(r'\.action\s*\(\s*$'),
        "action",
        "context_menu_action",
    ),
)


AGENT_DIFF_MULTILINE_STARTS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (
        re.compile(r'\bTooltip::for_action_title(?:_in)?\s*\(\s*$'),
        "Tooltip::for_action_title",
        "tooltip",
    ),
)

SETTINGS_UI_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\btitle:\s*("(?:\\.|[^"\\])*")(?:\.into\(\))?'),
        "settings_field_title",
        "setting_title",
        1,
    ),
    LinePattern(
        re.compile(r'\bdescription:\s*(?:Some\(\s*)?("(?:\\.|[^"\\])*")(?:\.into\(\))?'),
        "settings_field_description",
        "setting_description",
        1,
    ),
    LinePattern(
        re.compile(r'\bplaceholder:\s*(?:Some\()?("(?:\\.|[^"\\])*")'),
        "settings_field_placeholder",
        "setting_placeholder",
        1,
    ),
)

TOOL_PERMISSION_SETUP_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\bconst\s+SETTINGS_DISCLAIMER:\s*&str\s*=\s*("(?:\\.|[^"\\])*")'),
        "SETTINGS_DISCLAIMER",
        "tool_permissions_note",
        1,
    ),
    LinePattern(
        re.compile(r'\bname:\s*("(?:\\.|[^"\\])*"),'),
        "ToolInfo.name",
        "tool_permission_tool_name",
        1,
    ),
    LinePattern(
        re.compile(r'\bdescription:\s*("(?:\\.|[^"\\])*"),'),
        "ToolInfo.description",
        "tool_permission_tool_description",
        1,
    ),
    LinePattern(
        re.compile(r'\bregex_explanation:\s*("(?:\\.|[^"\\])*"),'),
        "ToolInfo.regex_explanation",
        "tool_permission_regex_explanation",
        1,
    ),
    LinePattern(
        re.compile(r'\bparts\.push\(\s*("1 rule")\.to_string\(\)\s*\)'),
        "tool_permissions_summary",
        "tool_permissions_summary",
        1,
    ),
    LinePattern(
        re.compile(r'\bparts\.push\(\s*format!\(\s*("(?:(?:\{\} rules)|(?:\{\} invalid))")'),
        "tool_permissions_summary",
        "tool_permissions_summary",
        1,
    ),
    LinePattern(
        re.compile(r'^\s*("(?:Always Deny|Always Allow|Always Confirm)")\s*,\s*$'),
        "render_rule_section",
        "tool_permission_rule_section_title",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*("If any of these regexes match, (?:the tool action will be denied\.|the action will be approved—unless an Always Confirm or Always Deny matches\.|a confirmation will be shown unless an Always Deny regex matches\.)")\s*,\s*$'
        ),
        "render_rule_section",
        "tool_permission_rule_section_description",
        1,
    ),
    LinePattern(
        re.compile(
            r'\bToolPermissionMode::[A-Za-z0-9_]+\s*=>\s*\(\s*("(?:Always Deny|Always Allow|Always Confirm)")\s*,'
        ),
        "tool_permission_rule_type_label",
        "tool_permission_rule_type_label",
        1,
    ),
    LinePattern(
        re.compile(
            r'"always_(?:allow|deny|confirm)"\s*=>\s*("(?:Always Deny|Always Allow|Always Confirm)")'
        ),
        "tool_permission_invalid_rule_type_label",
        "tool_permission_rule_type_label",
        1,
    ),
    LinePattern(
        re.compile(
            r'\bSome\(\s*("A pattern with that name already exists in this rule list\.")'
        ),
        "tool_permissions_validation",
        "tool_permissions_validation",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*("A pattern with that name already exists in this rule list\.")\s*$'
        ),
        "tool_permissions_validation",
        "tool_permissions_validation",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*("Invalid regex: \{err\}\. Pattern saved but will block this tool until fixed or removed\.")\s*$'
        ),
        "tool_permissions_validation",
        "tool_permissions_validation",
        1,
    ),
    LinePattern(
        re.compile(r'\bformat!\(\s*("(?:Denied: \{\}|Reason: \{\}|Invalid regex: \{err\}\. Pattern saved but will block this tool until fixed or removed\.)")'),
        "tool_permissions_format",
        "tool_permissions_message",
        1,
    ),
)

TOOL_PERMISSION_SETUP_MULTILINE_STARTS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (
        re.compile(r"^\s*const\s+HARDCODED_RULES_DESCRIPTION:\s*&str\s*=\s*$"),
        "HARDCODED_RULES_DESCRIPTION",
        "tool_permissions_security_note",
    ),
)

SETTINGS_UI_ROOT_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\bSettingsUiFile::User\s*=>\s*Some\(\s*("(?:\\.|[^"\\])*")\.to_string\(\)\s*\)'),
        "SettingsUiFile.display_name",
        "settings_file_label",
        1,
    ),
)

SCHEMA_DOC_COMMENT_PATTERN = LinePattern(
    ACTION_DOC_COMMENT_PATTERN, "rust_doc_comment", "rust_doc_comment", 1, rust_literal=False,
)

SETTINGS_CONTENT_LINE_PATTERNS: tuple[LinePattern, ...] = (
    SCHEMA_DOC_COMMENT_PATTERN,
    LinePattern(
        re.compile(r'\bToolPermissionMode::[A-Za-z0-9_]+\s*=>\s*write!\(\s*f,\s*("(?:\\.|[^"\\])*")\s*\)'),
        "ToolPermissionMode.display",
        "tool_permission_mode_label",
        1,
    ),
)

ANNOUNCEMENT_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\bheading:\s*("(?:\\.|[^"\\])*")(?:\.into\(\))?'),
        "announcement_heading",
        "announcement_heading",
        1,
    ),
    LinePattern(
        re.compile(r'\bdescription:\s*("(?:\\.|[^"\\])*")(?:\.into\(\))?'),
        "announcement_description",
        "announcement_description",
        1,
    ),
    LinePattern(
        re.compile(r'\bprimary_action_label:\s*("(?:\\.|[^"\\])*")(?:\.into\(\))?'),
        "announcement_primary_action",
        "announcement_primary_action",
        1,
    ),
    LinePattern(
        re.compile(r'\bsecondary_action_label:\s*("(?:\\.|[^"\\])*")(?:\.into\(\))?'),
        "announcement_secondary_action",
        "announcement_secondary_action",
        1,
    ),
)

ANNOUNCEMENT_BULLET_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'^\s*("(?:\\.|[^"\\])*")(?:\.into\(\))?,?\s*$'),
        "announcement_bullet",
        "announcement_bullet",
        1,
    ),
)

ALERT_MODAL_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(
            r'\b(?:primary_action|dismiss_label)\.unwrap_or_else\(\|\|\s*("(?:Ok|Cancel)")\.into\(\)\)'
        ),
        "AlertModal::default_footer",
        "button",
        1,
    ),
)

REPL_NOTEBOOK_UI_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\.unwrap_or_else\(\|\|\s*("Select Kernel")\.to_string\(\)\)'),
        "kernel_name_fallback",
        "kernel_selector_label",
        1,
    ),
)

ICON_LABEL_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\bSelf::new\s*\(\s*IconName::[A-Za-z0-9_]+,\s*("(?:\\.|[^"\\])*")'),
        "Self::new",
        "icon_label",
        1,
    ),
)

TITLE_BAR_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'("(?:\\.|[^"\\])*")\.to_string\(\)'),
        "to_string",
        "title_bar_label",
        1,
    ),
)

TITLE_BAR_UPDATE_VERSION_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\bformat!\(\s*("Update to Version: \{version\}")\s*\)'),
        "UpdateVersion.version_tooltip_message",
        "tooltip",
        1,
    ),
)


WORKSPACE_WELCOME_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\btitle:\s*("(?:\\.|[^"\\])*")'),
        "WelcomeSection.title",
        "welcome_section_title",
        1,
    ),
)


OUTLINE_PANEL_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\bNone\s*=>\s*\(None,\s*("(?:\\.|[^"\\])*")\.to_string\(\)'),
        "outline_external_file_name",
        "outline_external_file_label",
        1,
    ),
)


APP_MENU_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\bname:\s*("(?:\\.|[^"\\])*")\.into\(\)'),
        "Menu.name",
        "menu",
        1,
    ),
)


WORKSPACE_PANE_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'^\s*Split[A-Za-z0-9_]*\s*=>\s*("(?:\\.|[^"\\])*")'),
        "split_structs",
        "action_description",
        1,
    ),
    LinePattern(
        re.compile(r'\bend_slot_tooltip_text\s*=\s*("(?:\\.|[^"\\])*")'),
        "end_slot_tooltip_text",
        "tab_tooltip",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*const\s+(?:CONFLICT_MESSAGE|DELETED_MESSAGE):\s*&str\s*=\s*("(?:This file has changed on disk since you started editing it\. Do you want to overwrite it\?|This file has been deleted on disk since you started editing it\. Do you want to recreate it\?)");'
        ),
        "save_conflict_prompt",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*("\{\} contains unsaved edits\. Do you want to save it\?"),?\s*$'
        ),
        "dirty_message_for",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*None\s*=>\s*("This buffer contains unsaved edits\. Do you want to save it\?")'
            r'\.to_string\(\),?\s*$'
        ),
        "dirty_message_for",
        "prompt_message",
        1,
    ),
)


SIDEBAR_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\bshow_thread_title_toast\([^,\n]+,\s*("(?:\\.|[^"\\])*")'),
        "show_thread_title_toast",
        "toast",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*("No model is configured for summarizing thread titles\."),?\s*$'
        ),
        "show_thread_title_toast",
        "toast",
        1,
    ),
)


ZED_MOVE_TO_APPLICATIONS_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\bPromptButton::(?:ok|cancel|new)\(\s*("(?:\\.|[^"\\])*")'),
        "move_to_applications_prompt_answer",
        "prompt_answer",
        1,
    ),
)


PROJECT_PANEL_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\bformat!\(\s*("Discard changes to \{\}\?")'),
        "restore_file_prompt",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(
            r'("(?:Do you want to trash|Are you sure you want to permanently delete)")'
        ),
        "delete_prompt_message_start",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(r'("\{message_start\} \{\}\?")'),
        "delete_prompt_format",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*("\{message_start\} the following \{\} files\?\\n\{\}"),?\s*$'
        ),
        "delete_prompt_format",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(
            r'\bmessage\.push_str\(\s*("\\n\\nIt has unsaved changes, which will be lost\.")'
        ),
        "delete_prompt_unsaved_warning",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(
            r'\bmessage\.push_str\(\s*("\\n\\n1 of these has unsaved changes, which will be lost\.")'
        ),
        "delete_prompt_unsaved_warning",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(
            r'\bformat!\(\s*("\\n\\n\{dirty_buffers\} of these have unsaved changes, which will be lost\.")'
        ),
        "delete_prompt_unsaved_warning",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*("\\n\\n\{dirty_buffers\} of these have unsaved changes, which will be lost\.")'
        ),
        "delete_prompt_unsaved_warning",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(r'\blisted_names\.push\(\s*("\.\. 1 file not shown")\.into\(\)'),
        "delete_prompt_truncated_files",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(
            r'\blisted_names\.push\(\s*format!\(\s*("\.\. \{omitted_count\} files not shown")'
        ),
        "delete_prompt_truncated_files",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(r'\bSome\(\s*("This cannot be undone\.")'),
        "delete_prompt_detail",
        "prompt_detail",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*("(?:A file or folder with name \{\} |already exists in the destination folder\. |Do you want to replace it\?)"),?\s*$'
        ),
        "replace_prompt_message",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(r'&\[\s*("(?:Restore|Replace)")'),
        "project_panel_prompt_answer",
        "prompt_answer",
        1,
    ),
    LinePattern(
        re.compile(r'&\[\s*[^,\n]+,\s*("Cancel")'),
        "project_panel_prompt_answer",
        "prompt_answer",
        1,
    ),
    LinePattern(
        re.compile(r'\blet\s+operation\s*=\s*if\s+trash\s*\{\s*("Trash")'),
        "project_panel_prompt_answer",
        "prompt_answer",
        1,
    ),
    LinePattern(
        re.compile(r'\blet\s+operation\s*=\s*if\s+trash\s*\{[^}]+\}\s*else\s*\{\s*("Delete")'),
        "project_panel_prompt_answer",
        "prompt_answer",
        1,
    ),
)


GIT_PANEL_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\bpanel_button\s*\(\s*("(?:\\.|[^"\\])*")'),
        "panel_button",
        "button",
        1,
    ),
    LinePattern(
        re.compile(r'\bpanel_filled_button\s*\(\s*("(?:\\.|[^"\\])*")'),
        "panel_filled_button",
        "button",
        1,
    ),
    LinePattern(
        re.compile(r'\bformat!\(\s*("(?:Are you sure you want to discard changes to \{\}\?|\\nand \{\} more…)")'),
        "git_panel_prompt_format",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*\(\s*("(?:Are you sure you want to restore |Are you sure you want to discard changes to )")\s*,'
        ),
        "git_panel_prompt_fragment",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*\(\s*"(?:Are you sure you want to restore |Are you sure you want to discard changes to )"\s*,\s*("(?:Restore File|Discard Changes)")\s*\),?\s*$'
        ),
        "git_panel_prompt_answer",
        "prompt_answer",
        1,
    ),
    LinePattern(
        re.compile(r'^\s*("\{\}\{\}\?"),?\s*$'),
        "git_panel_prompt_format",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(r'\bprompt\(\s*("(?:Discard changes to these files\?|Trash these files\?)")'),
        "git_panel_prompt",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*("(?:Are you sure you want to discard changes to \{\}\?|Are you sure you want to discard changes to |Discard changes to these files\?|Pick which remote to fetch|Pick which remote to push to|Where would you like to initialize this git repository\?)"),?\s*$'
        ),
        "git_panel_prompt",
        "prompt_message",
        1,
    ),
    LinePattern(
        re.compile(r'^\s*("Discard Changes"),?\s*$'),
        "git_panel_prompt_answer",
        "prompt_answer",
        1,
    ),
    LinePattern(
        re.compile(r'&\[\s*("(?:\\.|[^"\\])*")'),
        "git_panel_prompt_answer",
        "prompt_answer",
        1,
    ),
    LinePattern(
        re.compile(r'&\[\s*"(?:\\.|[^"\\])*"\s*,\s*("(?:\\.|[^"\\])*")'),
        "git_panel_prompt_answer",
        "prompt_answer",
        1,
    ),
    LinePattern(
        re.compile(r'&\[\s*[^,\n]+\s*,\s*("Cancel")'),
        "git_panel_prompt_answer",
        "prompt_answer",
        1,
    ),
    LinePattern(
        re.compile(r'("(?:Remove co-authored-by|Add co-authored-by)"),\s*IconName::'),
        "git_panel_coauthor_tooltip",
        "tooltip",
        1,
    ),
    LinePattern(
        re.compile(r'^\s*("(?:Changes|History)")\.into\(\),\s*$'),
        "git_panel_tab",
        "tab_title",
        1,
    ),
    LinePattern(
        re.compile(r'^\s*Some\(\s*("(?:Delete|Create|Update)")\s*\),?\s*$'),
        "suggest_commit_message_action",
        "commit_message_prefix",
        1,
    ),
)


GIT_PANEL_MULTILINE_STARTS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (
        re.compile(r'\bpicker_prompt::prompt\s*\(\s*$'),
        "picker_prompt::prompt",
        "picker_prompt",
    ),
)


GIT_COMMIT_TOOLTIP_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\.unwrap_or(?:_else)?\(\s*("(?:<no name>|<no commit message>)")'),
        "git_commit_fallback",
        "git_commit_fallback",
        1,
    ),
)


GIT_BRANCH_PICKER_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\bformat!\(\s*("(?:Based off \{\}|Based off \{url\})")'),
        "branch_picker_subtitle",
        "branch_picker_subtitle",
        1,
    ),
    LinePattern(
        re.compile(r'("(?:Based off the current branch)")\.to_string\(\)'),
        "branch_picker_subtitle",
        "branch_picker_subtitle",
        1,
    ),
)


GIT_PICKER_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'GitPickerTab::(?:Branches|Stashes)\s*=>\s*("(?:Branches|Stashes)")'),
        "GitPickerTab.to_string",
        "git_picker_tab",
        1,
    ),
)


GIT_REMOTE_OUTPUT_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\bmessage:\s*("(?:Fetch: Already up to date|Pull: Already up to date)")'),
        "SuccessMessage.message",
        "git_remote_toast",
        1,
    ),
    LinePattern(
        re.compile(
            r'\bformat!\(\s*('
            r'"(?:Synchronized with \{\}'
            r'|Received \{\} file change\{\} from \{\}'
            r'|Fast forwarded from \{\}'
            r'|Merged \{\} file change\{\} from \{\}'
            r'|Merged from \{\}'
            r'|Successfully rebased from \{\}'
            r'|Successfully pulled from \{\}'
            r'|Pushed \{\} to \{\})")'
        ),
        "SuccessMessage.message",
        "git_remote_toast",
        1,
    ),
    LinePattern(
        re.compile(r'("(?:Synchronized with remotes)")\.into\(\)'),
        "SuccessMessage.message",
        "git_remote_toast",
        1,
    ),
    LinePattern(
        re.compile(r'("(?:Push: Everything is up-to-date)")\.to_string\(\)'),
        "SuccessMessage.message",
        "git_remote_toast",
        1,
    ),
)


GIT_TEXT_DIFF_VIEW_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\btitle:\s*format!\(\s*("(?:\\.|[^"\\])*")'),
        "TextDiffView.title",
        "git_diff_title",
        1,
    ),
    LinePattern(
        re.compile(r'\bpath:\s*Some\(\s*format!\(\s*("(?:\\.|[^"\\])*")'),
        "TextDiffView.path",
        "git_diff_path",
        1,
    ),
)


GIT_WORKTREE_PICKER_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(
            r'\bformat!\(\s*("(?:Create new worktree based on \{branch_label\}|Create new worktree based on \{default_branch_name\})")'
        ),
        "WorktreePicker.create_label",
        "git_worktree_picker_label",
        1,
    ),
)


ACTIVITY_INDICATOR_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(
            r'\bformat!\(\s*('
            r'"(?:Language server \{server_name\}:\\n\\n\{status\}'
            r'|\(\{server_name\}\) (?:Warning|Error): '
            r'|(?:Installing|Updating|Removing) \{extension_id\} extension…)"'
            r')'
        ),
        "activity_indicator_format",
        "status_message",
        1,
    ),
    LinePattern(
        re.compile(r'\bwrite!\(\s*&mut\s+message,\s*(" \+ \{\} more")'),
        "activity_indicator_message_suffix",
        "status_message",
        1,
    ),
)


LANGUAGE_SELECTOR_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\blabel\.push_str\s*\(\s*("(?:\\.|[^"\\])*")'),
        "language_selector_current_suffix",
        "language_selector_label",
        1,
    ),
)


# `tab_extra_context_menu_actions` implementations return `(label, action)`
# tuples whose labels are rendered verbatim as tab context menu entries
# (`workspace/src/pane.rs`).
TAB_CONTEXT_MENU_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\(("(?:\\.|[^"\\])*")\.into\(\),\s*Box::new\('),
        "tab_context_menu_action",
        "context_menu_action",
        1,
    ),
    LinePattern(
        re.compile(r'^\s*("(?:\\.|[^"\\])*")\.into\(\),\s*$'),
        "tab_context_menu_action",
        "context_menu_action",
        1,
    ),
)


LSP_BUTTON_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(
            r'(?:Some\(\s*)?\(?\s*Color::[A-Za-z]+,\s*("(?:Starting…|Stopped|Error|Running|Warning)")'
        ),
        "lsp_status_label",
        "status_label",
        1,
    ),
)


INLINE_PROMPT_EDITOR_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r"^\s*(\"(?:Changes will be discarded|Changes won't be discarded)\"),?\s*$"),
        "Tooltip::with_meta",
        "tooltip_meta",
        1,
    ),
)

EDITOR_GUTTER_TOOLTIP_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(
            r'^\s*Self::Set(?:Bookmark|Breakpoint)\s*=>\s*'
            r'("(?:Set Bookmark|Set Breakpoint)")\s*,?\s*$'
        ),
        "GutterButtonIntent.as_str",
        "tooltip",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*const RIGHT_CLICK_HINT:\s*&str\s*=\s*'
            r'("right-click for more options");\s*$'
        ),
        "GutterButtonTooltip.meta_text",
        "tooltip_meta",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*GutterButtonIntent::Set(?:Bookmark|Breakpoint)\s*=>\s*'
            r'("(?:breakpoint|bookmark)")\s*,?\s*$'
        ),
        "GutterButtonTooltip.meta_text",
        "tooltip_meta",
        1,
    ),
)


KEYMAP_EDITOR_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(
            r'\.header\(vec!\["",\s*("Action"),\s*"Arguments",\s*"Keystrokes",\s*"Context",\s*"Source"\]'
        ),
        "Table.header",
        "table_header",
        1,
    ),
    LinePattern(
        re.compile(
            r'\.header\(vec!\["",\s*"Action",\s*("Arguments"),\s*"Keystrokes",\s*"Context",\s*"Source"\]'
        ),
        "Table.header",
        "table_header",
        1,
    ),
    LinePattern(
        re.compile(
            r'\.header\(vec!\["",\s*"Action",\s*"Arguments",\s*("Keystrokes"),\s*"Context",\s*"Source"\]'
        ),
        "Table.header",
        "table_header",
        1,
    ),
    LinePattern(
        re.compile(
            r'\.header\(vec!\["",\s*"Action",\s*"Arguments",\s*"Keystrokes",\s*("Context"),\s*"Source"\]'
        ),
        "Table.header",
        "table_header",
        1,
    ),
    LinePattern(
        re.compile(
            r'\.header\(vec!\["",\s*"Action",\s*"Arguments",\s*"Keystrokes",\s*"Context",\s*("Source")\]'
        ),
        "Table.header",
        "table_header",
        1,
    ),
    LinePattern(
        re.compile(r'anyhow::ensure!\([^,]+,\s*("Keystrokes cannot be empty")'),
        "validate_keystrokes",
        "input_error",
        1,
    ),
    LinePattern(
        re.compile(
            r'\.context\(\s*('
            r'"(?:Failed to parse key context'
            r'|Failed to validate action arguments'
            r'|Could not save updated keybinding)"'
            r')'
        ),
        "InputError.context",
        "input_error",
        1,
    ),
    LinePattern(
        re.compile(
            r'\bformat!\(\s*("(?:Your keybind would conflict with the \\"\{\}\\" action and \{\} other bindings|Your keybind would conflict with the \\"\{\}\\" action)")'
        ),
        "InputError.warning",
        "input_warning",
        1,
    ),
    LinePattern(
        re.compile(r'("(?:Your keybind would conflict with other actions)")\.to_string\(\)'),
        "InputError.warning",
        "input_warning",
        1,
    ),
)


KEYMAP_EDITOR_MULTILINE_STARTS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (
        re.compile(r'\.map\(add_filter\(\s*$'),
        "add_filter",
        "filter_label",
    ),
)


AGENT_MODEL_SELECTOR_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(
            r'\b(?:LanguageModelPickerEntry|ModelPickerEntry)::Separator\(\s*("(?:Favorite|Recommended|All)")\.into\(\)\s*\)'
        ),
        "model_selector_separator",
        "picker_separator",
        1,
    ),
)


AGENT_MANAGE_PROFILES_MODAL_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\.unwrap_or_else\(\|\|\s*("Unknown")\.into\(\)\)'),
        "profile_name_fallback",
        "profile_name_fallback",
        1,
    ),
)


AGENT_THREAD_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(
            r'\bformat!\(\s*("(?:Always for `\{\}` commands|Always for `\{\}`)")'
        ),
        "permission_option_label",
        "permission_option",
        1,
    ),
    LinePattern(
        re.compile(r'("(?:Only this time)")\.to_string\(\)'),
        "permission_option_label",
        "permission_option",
        1,
    ),
)


AGENT_THREAD_VIEW_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'^\s*("\{\} is not available with Zero Data Retention\.")'),
        "thread_error_message",
        "thread_error_message",
        1,
    ),
    LinePattern(
        re.compile(
            r'\bformat!\(\s*("(?:Stop Following the \{\}|Stop Following \{\}|Follow the \{\}|Follow \{\})")'
        ),
        "agent_follow_tooltip",
        "tooltip",
        1,
    ),
)

COLLAB_PANEL_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\bformat!\(\s*("(?:Invite \{username\} to Join Call|Call \{username\})")'),
        "contact_call_tooltip",
        "tooltip",
        1,
    ),
)


AGENT_ELICITATION_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(
            r'\bformat!\(\s*("'
            r'(?:\{\} is required'
            r'|\{\} needs more selections'
            r'|\{\} has too many selections'
            r'|\{title\} must be a number'
            r'|\{title\} must be a finite number'
            r'|\{title\} must be at least \{minimum\}'
            r'|\{title\} must be at most \{maximum\}'
            r'|\{title\} must be an integer'
            r'|\{title\} is too short'
            r'|\{title\} is too long'
            r'|\{title\} is too long to validate safely'
            r'|\{title\} must be one of the provided options'
            r'|\{title\} has an invalid validation pattern'
            r'|\{title\} has a validation pattern that is too complex'
            r'|\{title\} has an invalid validation format'
            r'|\{title\} does not match the requested constraints'
            r'|\{title\} does not match the requested pattern'
            r'|\{title\} must be \{format\})")'
        ),
        "Elicitation.validation",
        "elicitation_validation_error",
        1,
    ),
    LinePattern(
        re.compile(r'^\s*Some\(\s*("(?:an email address|a URI|a date|a date and time)")\s*\)'),
        "string_format_label",
        "elicitation_format_label",
        1,
    ),
)


AGENT_SKILL_LOAD_ERROR_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\bmessage:\s*format!\(\s*("(?:\\.|[^"\\])*")'),
        "SkillLoadError.message",
        "skill_load_error",
        1,
    ),
)


RUST_LANGUAGE_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\blabel:\s*("(?:\\.|[^"\\])*")\.into\(\)'),
        "TaskTemplate.label",
        "task_template_label",
        1,
    ),
)


RUST_LANGUAGE_MULTILINE_STARTS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (
        re.compile(r'^\s*label:\s*format!\(\s*$'),
        "TaskTemplate.label",
        "task_template_label",
    ),
)


CLOUD_PROVIDER_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(
            r'^\s*Some\(Plan::[A-Za-z0-9_]+\)\s*=>\s*Some\('
            r'("Subscribed to (?:\\.|[^"\\])+")\.into\(\)\),\s*$'
        ),
        "InlineProviderSettings.title",
        "label",
        1,
    ),
)


LANGUAGE_MODEL_PROVIDER_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'^\s*name:\s*("(?:Low|Medium|High|Max|Minimal|Extra High)")\.into\(\),'),
        "LanguageModelEffortLevel.name",
        "language_model_effort_label",
        1,
    ),
    LinePattern(
        re.compile(
            r'("(?:API key configured|Signed in|Using automatic credentials \(AWS default chain\)|Using IAM credentials|Using Bedrock API Key|Not authenticated)")\.(?:to_string|into)\(\)'
        ),
        "ConfiguredApiCard::new",
        "configured_api_card_label",
        1,
    ),
    LinePattern(
        re.compile(
            r'\bformat!\(\s*("(?:API key configured for \{\}|Signed in as \{(?:e|email)\}|API key set in \{API_KEY_ENV_VAR_NAME\} environment variable\.?|Using AWS profile: \{profile_name\}|Using AWS SSO profile: \{profile_name\}|Using IAM credentials from \{\} and \{\} environment variables|Using Bedrock API Key from \{\} environment variable)")'
        ),
        "ConfiguredApiCard::new",
        "configured_api_card_label",
        1,
    ),
    LinePattern(
        re.compile(r'\bsection_header\(\s*("(?:Static Credentials|Using the API key)")\.into\(\)'),
        "section_header",
        "section_header",
        1,
    ),
)


LANGUAGE_MODEL_REGISTRY_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'^\s*#\[error\(\s*("(?:\\.|[^"\\])*")'),
        "ConfigurationError",
        "configuration_error",
        1,
    ),
)


DEBUGGER_BREAKPOINT_LIST_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'SelectedBreakpointKind::[A-Za-z]+\s*=>\s*("(?:\\.|[^"\\])*")'),
        "breakpoint_control_tooltip",
        "tooltip",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*("Exception Breakpoints cannot be removed from the breakpoint list"),?\s*$'
        ),
        "breakpoint_control_tooltip",
        "tooltip",
        1,
    ),
    LinePattern(
        re.compile(r'\(\s*("(?:Disable Breakpoint|Enable Breakpoint)")\s*,'),
        "breakpoint_control_tooltip",
        "tooltip",
        1,
    ),
    LinePattern(
        re.compile(r'^\s*("(?:Disable Breakpoint|Enable Breakpoint)"),?\s*$'),
        "breakpoint_control_tooltip",
        "tooltip",
        1,
    ),
    LinePattern(
        re.compile(
            r'\(\s*"(?:Disable Breakpoint|Enable Breakpoint)"\s*,\s*("(?:Disable a breakpoint without removing it from the list|Re-enable a breakpoint)")'
        ),
        "breakpoint_control_tooltip",
        "tooltip_meta",
        1,
    ),
    LinePattern(
        re.compile(
            r'^\s*("(?:Disable a breakpoint without removing it from the list|Re-enable a breakpoint)"),?\s*$'
        ),
        "breakpoint_control_tooltip",
        "tooltip_meta",
        1,
    ),
)


LSP_LOG_VIEW_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\((?:TraceValue::[A-Za-z]+|MessageType::[A-Z]+),\s*("(?:\\.|[^"\\])*")\)'),
        "lsp_log_menu",
        "context_menu_entry",
        1,
    ),
)


WORKSPACE_MULTI_WORKSPACE_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'\(SidebarDockPosition::(?:Left|Right),\s*("(?:Left|Right)")\)'),
        "sidebar_side_context_menu",
        "context_menu_entry",
        1,
    ),
)


AGENT_ENTRY_VIEW_STATE_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'^\s*("Edit message － @ to include context"),?\s*$'),
        "MessageEditor::new",
        "placeholder",
        1,
    ),
)


DEBUGGER_DAP_LOG_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(
            r'^\s*const\s+(?:ADAPTER_LOGS|RPC_MESSAGES|INITIALIZATION_SEQUENCE):\s*&str\s*=\s*("(?:\\.|[^"\\])*")'
        ),
        "dap_log_view_label",
        "debugger_view_label",
        1,
    ),
)


DEBUGGER_NEW_PROCESS_MODE_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'^\s*NewProcessMode::(?:Task|Debug|Attach|Launch)\s*=>\s*("(?:\\.|[^"\\])*")'),
        "NewProcessMode.display",
        "debugger_mode_label",
        1,
    ),
)


COPILOT_SIGN_IN_LINE_PATTERNS: tuple[LinePattern, ...] = (
    LinePattern(
        re.compile(r'^\s*const\s+ERROR_LABEL:\s*&str\s*=\s*("(?:\\.|[^"\\])*");'),
        "copilot_status_label",
        "status_message",
        1,
    ),
    LinePattern(
        re.compile(r'\blet\s+(?:start_label|no_status_label)\s*=\s*("(?:\\.|[^"\\])*")'),
        "copilot_status_label",
        "status_message",
        1,
    ),
)


COPILOT_SIGN_IN_MULTILINE_STARTS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (
        re.compile(r'^\s*const\s+ERROR_LABEL:\s*&str\s*=\s*$'),
        "copilot_status_label",
        "status_message",
    ),
)


def _dedupe_occurrences(occurrences: list[StringOccurrence]) -> list[StringOccurrence]:
    seen: set[tuple[str, str, int]] = set()
    unique: list[StringOccurrence] = []
    for occurrence in occurrences:
        key = (occurrence.file, occurrence.source, occurrence.line)
        if key in seen:
            continue
        seen.add(key)
        unique.append(occurrence)
    return unique
