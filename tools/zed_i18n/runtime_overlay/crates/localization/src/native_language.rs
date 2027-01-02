//! Makes the text that macOS adds itself (Writing Tools, AutoFill, Dictation,
//! ...) follow the `ui_locale` setting.
//!
//! macOS picks that language from the `AppleLanguages` preference when the app
//! starts. An explicit `ui_locale` is therefore written to the app's own
//! preferences, which take precedence over the system-wide language list.

use std::ptr;

use core_foundation::{
    array::CFArray,
    base::{CFType, TCFType as _},
    propertylist::{CFPropertyList, CFPropertyListSubClass as _},
    string::CFString,
};
use core_foundation_sys::{
    preferences::{
        CFPreferencesAppSynchronize, CFPreferencesCopyValue, CFPreferencesSetAppValue,
        kCFPreferencesAnyApplication, kCFPreferencesAnyHost, kCFPreferencesCurrentApplication,
        kCFPreferencesCurrentUser,
    },
    string::CFStringRef,
};

const LANGUAGES_KEY: &str = "AppleLanguages";
/// What Zed last wrote to [`LANGUAGES_KEY`]. System Settings stores its
/// per-app language there too, and only Zed's own value may be removed.
const WRITTEN_KEY: &str = "ZedI18nAppleLanguages";

/// The system languages, if they are currently hidden behind `ui_locale`.
pub(crate) fn overridden_system_languages() -> Option<Vec<String>> {
    // SAFETY: These are immutable constants exported by CoreFoundation.
    unsafe {
        read(WRITTEN_KEY, kCFPreferencesCurrentApplication)?;
        read(LANGUAGES_KEY, kCFPreferencesAnyApplication)
    }
}

pub(crate) fn apply(ui_locale: Option<&str>) {
    // SAFETY: These are immutable constants exported by CoreFoundation.
    let (any_application, this_application) = unsafe {
        (
            kCFPreferencesAnyApplication,
            kCFPreferencesCurrentApplication,
        )
    };
    if let Some(ui_locale) = ui_locale {
        // Keep the system languages as fallbacks: their order also decides
        // which regional glyphs are used for Han characters.
        let mut languages = read(LANGUAGES_KEY, any_application).unwrap_or_default();
        languages.retain(|language| language != ui_locale);
        languages.insert(0, ui_locale.to_owned());
        write(LANGUAGES_KEY, Some(&languages));
        write(WRITTEN_KEY, Some(&languages));
    } else if let Some(written) = read(WRITTEN_KEY, this_application) {
        if read(LANGUAGES_KEY, this_application) == Some(written) {
            write(LANGUAGES_KEY, None);
        }
        write(WRITTEN_KEY, None);
    } else {
        return;
    }
    // SAFETY: The argument is a constant exported by CoreFoundation.
    if unsafe { CFPreferencesAppSynchronize(this_application) } == 0 {
        log::error!("failed to save the macOS menu languages");
    }
}

/// Reads a list of strings from exactly one preferences domain.
fn read(key: &str, application: CFStringRef) -> Option<Vec<String>> {
    let key = CFString::new(key);
    // SAFETY: All arguments are valid CFStrings. The returned value is
    // either null or owned by the caller (the "Copy" rule).
    let value = unsafe {
        let value = CFPreferencesCopyValue(
            key.as_concrete_TypeRef(),
            application,
            kCFPreferencesCurrentUser,
            kCFPreferencesAnyHost,
        );
        if value.is_null() {
            return None;
        }
        CFPropertyList::wrap_under_create_rule(value)
    };
    value
        .downcast_into::<CFArray>()?
        .iter()
        .map(|item| {
            // SAFETY: Property list arrays only contain CoreFoundation
            // objects, and the array keeps them alive during the iteration.
            let item = unsafe { CFType::wrap_under_get_rule(*item) };
            item.downcast::<CFString>().map(|item| item.to_string())
        })
        .collect()
}

/// Writes to this app's own preferences. `None` removes the key.
fn write(key: &str, value: Option<&[String]>) {
    let key = CFString::new(key);
    let value = value.map(|items| {
        let items = items
            .iter()
            .map(|item| CFString::new(item))
            .collect::<Vec<_>>();
        CFArray::from_CFTypes(&items)
            .into_untyped()
            .to_CFPropertyList()
    });
    // SAFETY: The key and the value outlive the call, and a null value is
    // the documented way to remove a key.
    unsafe {
        CFPreferencesSetAppValue(
            key.as_concrete_TypeRef(),
            value
                .as_ref()
                .map_or(ptr::null(), |value| value.as_concrete_TypeRef()),
            kCFPreferencesCurrentApplication,
        );
    }
}
