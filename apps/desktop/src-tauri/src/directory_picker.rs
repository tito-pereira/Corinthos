// SPDX-License-Identifier: MPL-2.0
//! Native selection obtains a path; Python validates project and provider operations.

use std::{path::Path, sync::{Mutex, MutexGuard}};

pub const UNAVAILABLE: &str = "The folder picker is unavailable. Enter a local directory manually.";
pub const FAILED: &str = "The folder picker could not select a directory. Try again or enter a path manually.";
pub const PROVIDER_UNAVAILABLE: &str = "The provider file picker is unavailable.";
pub const PROVIDER_FAILED: &str = "The provider file picker could not select a file. Try again.";
const INVALID: &str = "Select an ordinary absolute local directory.";
const PROVIDER_INVALID: &str = "Select an ordinary absolute local provider executable or JavaScript entrypoint.";
static OPEN: Mutex<()> = Mutex::new(());

fn acquire() -> Result<MutexGuard<'static, ()>, &'static str> {
    OPEN.try_lock().map_err(|_| "A file or folder picker is already open.")
}

fn checked_path(path: String) -> Result<String, &'static str> {
    checked_local_path(path, true)
}

fn checked_provider_path(path: String) -> Result<String, &'static str> {
    let extension = Path::new(&path).extension().and_then(|value| value.to_str())
        .map(str::to_ascii_lowercase);
    if !matches!(extension.as_deref(), Some("exe" | "js" | "mjs" | "cjs")) {
        return Err(PROVIDER_INVALID);
    }
    checked_local_path(path, false)
}

fn checked_local_path(path: String, directory: bool) -> Result<String, &'static str> {
    let invalid = if directory { INVALID } else { PROVIDER_INVALID };
    if !crate::workspace::valid_root(&path) {
        return Err(invalid);
    }
    for (index, current) in Path::new(&path).ancestors().enumerate() {
        let metadata = std::fs::symlink_metadata(current).map_err(|_| invalid)?;
        let expected = if index == 0 && !directory { metadata.is_file() } else { metadata.is_dir() };
        if !expected || metadata.file_type().is_symlink() {
            return Err(invalid);
        }
        #[cfg(windows)]
        {
            use std::os::windows::fs::MetadataExt;
            const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x400;
            if metadata.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0 {
                return Err(invalid);
            }
        }
    }
    Ok(path)
}

#[cfg(all(feature = "desktop", windows))]
pub fn select(owner: windows::Win32::Foundation::HWND) -> Result<Option<String>, &'static str> {
    select_kind(owner, true)
}

#[cfg(all(feature = "desktop", windows))]
pub fn select_provider(owner: windows::Win32::Foundation::HWND) -> Result<Option<String>, &'static str> {
    select_kind(owner, false)
}

#[cfg(all(feature = "desktop", windows))]
fn select_kind(owner: windows::Win32::Foundation::HWND, directory: bool) -> Result<Option<String>, &'static str> {
    use windows::{
        core::{w, HRESULT},
        Win32::{
            Foundation::ERROR_CANCELLED,
            System::Com::{CoCreateInstance, CoInitializeEx, CoTaskMemFree, CoUninitialize,
                CLSCTX_INPROC_SERVER, COINIT_APARTMENTTHREADED, COINIT_DISABLE_OLE1DDE},
            UI::Shell::{FileOpenDialog, IFileOpenDialog, FOS_FORCEFILESYSTEM, FOS_NOCHANGEDIR,
                FOS_FILEMUSTEXIST, FOS_PATHMUSTEXIST, FOS_PICKFOLDERS, SIGDN_FILESYSPATH},
        },
    };
    struct Apartment;
    impl Drop for Apartment {
        fn drop(&mut self) { unsafe { CoUninitialize() }; }
    }
    let failed = if directory { FAILED } else { PROVIDER_FAILED };
    let _open = acquire()?;
    // This function runs on a fresh STA thread; interfaces drop before its apartment.
    unsafe { CoInitializeEx(None, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE) }
        .ok().map_err(|_| failed)?;
    let _apartment = Apartment;
    let dialog: IFileOpenDialog = unsafe { CoCreateInstance(&FileOpenDialog, None, CLSCTX_INPROC_SERVER) }
        .map_err(|_| failed)?;
    let options = unsafe { dialog.GetOptions() }.map_err(|_| failed)?;
    let kind = if directory { FOS_PICKFOLDERS } else { FOS_FILEMUSTEXIST };
    unsafe { dialog.SetOptions(options | kind | FOS_FORCEFILESYSTEM | FOS_PATHMUSTEXIST | FOS_NOCHANGEDIR) }
        .map_err(|_| failed)?;
    if !directory {
        unsafe { dialog.SetTitle(w!("Select provider executable or JavaScript entrypoint")) }
            .map_err(|_| failed)?;
    }
    if let Err(error) = unsafe { dialog.Show(Some(owner)) } {
        return if error.code() == HRESULT::from_win32(ERROR_CANCELLED.0) {
            Ok(None)
        } else {
            Err(failed)
        };
    }
    let item = unsafe { dialog.GetResult() }.map_err(|_| failed)?;
    let raw = unsafe { item.GetDisplayName(SIGDN_FILESYSPATH) }.map_err(|_| failed)?;
    let selected = unsafe { raw.to_string() };
    unsafe { CoTaskMemFree(Some(raw.0.cast())) };
    let selected = selected.map_err(|_| if directory { INVALID } else { PROVIDER_INVALID })?;
    if directory { checked_path(selected) } else { checked_provider_path(selected) }.map(Some)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_one_dialog_can_be_pending() {
        let first = acquire().unwrap();
        assert!(acquire().is_err());
        drop(first);
        assert!(acquire().is_ok());
    }

    #[test]
    fn selection_requires_an_existing_absolute_directory() {
        let base = std::env::temp_dir().join(format!("corinthos-picker-{}-{}", std::process::id(),
            std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_nanos()));
        std::fs::create_dir(&base).unwrap();
        let selected = base.join("Café folder");
        std::fs::create_dir(&selected).unwrap();
        assert_eq!(checked_path(selected.to_str().unwrap().to_owned()), Ok(selected.to_str().unwrap().to_owned()));
        let file = base.join("file.txt");
        std::fs::write(&file, b"owner bytes").unwrap();
        for value in ["relative".to_owned(), file.to_str().unwrap().to_owned(),
            base.join("missing").to_str().unwrap().to_owned(), "\0".to_owned()] {
            assert_eq!(checked_path(value), Err(INVALID));
        }
        #[cfg(windows)]
        for value in [r"\\host\share", r"\\?\C:\folder", "C:relative", "C:/folder:stream"] {
            assert_eq!(checked_path(value.to_owned()), Err(INVALID));
        }
        std::fs::remove_file(file).unwrap();
        std::fs::remove_dir(selected).unwrap();
        std::fs::remove_dir(base).unwrap();
    }

    #[test]
    fn provider_selection_accepts_only_existing_ordinary_entrypoint_files() {
        let base = std::env::temp_dir().join(format!("corinthos-provider-picker-{}-{}", std::process::id(),
            std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_nanos()));
        std::fs::create_dir(&base).unwrap();
        for name in ["provider.exe", "provider.EXE", "gemini.js", "entry.mjs", "entry.cjs"] {
            let path = base.join(name);
            std::fs::write(&path, b"entrypoint fixture").unwrap();
            let path = path.to_str().unwrap().to_owned();
            assert_eq!(checked_provider_path(path.clone()), Ok(path));
        }
        for name in ["wrapper.cmd", "wrapper.bat", "wrapper.ps1", "notes.txt"] {
            let path = base.join(name);
            std::fs::write(&path, b"not an entrypoint").unwrap();
            assert!(checked_provider_path(path.to_str().unwrap().to_owned()).is_err());
        }
        for value in [base.to_str().unwrap().to_owned(), "relative.exe".to_owned(),
            base.join("missing.exe").to_str().unwrap().to_owned(), "\0".to_owned()] {
            assert!(checked_provider_path(value).is_err());
        }
        for entry in std::fs::read_dir(&base).unwrap() {
            std::fs::remove_file(entry.unwrap().path()).unwrap();
        }
        std::fs::remove_dir(base).unwrap();
    }
}
