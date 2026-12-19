use pyo3::exceptions::{PyIOError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyModule};
use std::collections::HashSet;
use std::fs::{self, File, OpenOptions};
use std::io::{Read, Write};
use std::path::{Component, Path, PathBuf};
use zip::ZipArchive;

const MAX_ENTRIES: usize = 250_000;
const MAX_ENTRY_BYTES: u64 = 1024 * 1024 * 1024;
const MAX_TOTAL_BYTES: u64 = 16 * 1024 * 1024 * 1024;
const COPY_BUFFER_BYTES: usize = 1024 * 1024;

fn py_value_error(message: impl ToString) -> PyErr {
    PyValueError::new_err(message.to_string())
}

fn py_io_error(message: impl ToString) -> PyErr {
    PyIOError::new_err(message.to_string())
}

fn regular_file(path: &Path) -> PyResult<()> {
    let metadata = fs::symlink_metadata(path).map_err(py_io_error)?;
    if !metadata.file_type().is_file() {
        return Err(py_value_error("Archive must be a regular, non-symlink file."));
    }
    Ok(())
}

fn normalized_entry_name(name: &str) -> PyResult<String> {
    if name.is_empty() || name.contains('\0') {
        return Err(py_value_error("Archive entry has an empty or invalid name."));
    }
    let normalized = name.replace('\\', "/");
    if normalized.starts_with('/')
        || normalized.starts_with("//")
        || normalized.contains(':')
    {
        return Err(py_value_error(format!("Unsafe rooted archive entry: {name:?}")));
    }
    for component in Path::new(&normalized).components() {
        match component {
            Component::Normal(_) => {}
            _ => return Err(py_value_error(format!("Unsafe archive entry path: {name:?}"))),
        }
    }
    if normalized.split('/').any(|part| part.is_empty() || part == "." || part == "..") {
        return Err(py_value_error(format!("Unsafe archive entry path: {name:?}")));
    }
    Ok(normalized)
}

fn ensure_empty_output(path: &Path) -> PyResult<()> {
    if path.exists() {
        let metadata = fs::symlink_metadata(path).map_err(py_io_error)?;
        if !metadata.is_dir() || metadata.file_type().is_symlink() {
            return Err(py_value_error("Extraction destination must be a regular directory."));
        }
        if fs::read_dir(path).map_err(py_io_error)?.next().is_some() {
            return Err(py_value_error("Choose a new or empty extraction directory."));
        }
    } else {
        fs::create_dir_all(path).map_err(py_io_error)?;
    }
    Ok(())
}

fn ensure_no_linked_parents(root: &Path, destination: &Path) -> PyResult<()> {
    let relative = destination.strip_prefix(root)
        .map_err(|_| py_value_error("Archive entry escaped the extraction directory."))?;
    let mut current = root.to_path_buf();
    let mut components = relative.components().peekable();
    while let Some(component) = components.next() {
        current.push(component.as_os_str());
        if components.peek().is_some() && current.exists() {
            let metadata = fs::symlink_metadata(&current).map_err(py_io_error)?;
            if metadata.file_type().is_symlink() || !metadata.is_dir() {
                return Err(py_value_error("Extraction path traverses a link or non-directory."));
            }
        }
    }
    Ok(())
}

#[pyfunction]
fn is_zip_archive(path: &str) -> PyResult<bool> {
    let source = Path::new(path);
    regular_file(source)?;
    let mut file = File::open(source).map_err(py_io_error)?;
    let mut signature = [0u8; 4];
    let count = file.read(&mut signature).map_err(py_io_error)?;
    Ok(count == 4 && (&signature == b"PK\x03\x04" || &signature == b"PK\x05\x06" || &signature == b"PK\x07\x08"))
}

#[pyfunction]
fn inspect_zip<'py>(py: Python<'py>, path: &str) -> PyResult<Bound<'py, PyDict>> {
    let source = Path::new(path);
    regular_file(source)?;
    let file = File::open(source).map_err(py_io_error)?;
    let mut archive = ZipArchive::new(file).map_err(py_value_error)?;
    if archive.len() > MAX_ENTRIES {
        return Err(py_value_error(format!("ZIP archive exceeds the {MAX_ENTRIES} entry listing limit.")));
    }

    let rows = PyList::empty_bound(py);
    let mut seen = HashSet::new();
    for index in 0..archive.len() {
        let entry = archive.by_index(index).map_err(py_value_error)?;
        let raw_name = entry.name().to_string();
        let is_directory = entry.is_dir();
        let name = if is_directory {
            raw_name.trim_end_matches('/').to_string()
        } else {
            normalized_entry_name(&raw_name)?
        };
        if name.is_empty() {
            continue;
        }
        if !seen.insert(name.to_lowercase()) {
            return Err(py_value_error(format!("ZIP archive contains a duplicate entry path: {name}")));
        }
        let row = PyDict::new_bound(py);
        row.set_item("name", name)?;
        row.set_item("size", entry.size())?;
        row.set_item("compressed_size", entry.compressed_size())?;
        row.set_item("offset", entry.data_start())?;
        row.set_item("type", if is_directory { "directory" } else { "file" })?;
        row.set_item("compression", format!("{:?}", entry.compression()))?;
        rows.append(row)?;
    }

    let result = PyDict::new_bound(py);
    let format = PyDict::new_bound(py);
    format.set_item("tag", "ZIP")?;
    format.set_item("description", "ZIP / ZIP64 archive (KotoBridge in-process reader)")?;
    format.set_item("can_write", false)?;
    format.set_item("hierarchical", true)?;
    result.set_item("success", true)?;
    result.set_item("provider", "KotoBridge ArchiveCore")?;
    result.set_item("format", format)?;
    result.set_item("entry_count", rows.len())?;
    result.set_item("entries", rows)?;
    Ok(result)
}

#[pyfunction]
fn extract_zip<'py>(
    py: Python<'py>,
    archive_path: &str,
    output_folder: &str,
    entry_names: Vec<String>,
) -> PyResult<Bound<'py, PyDict>> {
    if entry_names.is_empty() {
        return Err(py_value_error("Select at least one archive entry to extract."));
    }
    let source = Path::new(archive_path);
    regular_file(source)?;
    let output_root = PathBuf::from(output_folder);
    ensure_empty_output(&output_root)?;

    let file = File::open(source).map_err(py_io_error)?;
    let mut archive = ZipArchive::new(file).map_err(py_value_error)?;
    if archive.len() > MAX_ENTRIES {
        return Err(py_value_error(format!("ZIP archive exceeds the {MAX_ENTRIES} entry listing limit.")));
    }

    let mut wanted = HashSet::new();
    for name in &entry_names {
        let normalized = normalized_entry_name(name)?;
        if !wanted.insert(normalized.to_lowercase()) {
            return Err(py_value_error(format!("Duplicate selected archive entry: {normalized}")));
        }
    }

    let mut indices = Vec::with_capacity(wanted.len());
    let mut found = HashSet::new();
    let mut seen_archive_names = HashSet::new();
    for index in 0..archive.len() {
        let entry = archive.by_index(index).map_err(py_value_error)?;
        if entry.is_dir() {
            continue;
        }
        let name = normalized_entry_name(entry.name())?;
        let key = name.to_lowercase();
        if !seen_archive_names.insert(key.clone()) {
            return Err(py_value_error(format!("ZIP archive contains a duplicate entry path: {name}")));
        }
        if wanted.contains(&key) {
            if entry.size() > MAX_ENTRY_BYTES {
                return Err(py_value_error(format!("Selected entry exceeds the 1-GiB limit: {name}")));
            }
            indices.push((index, name.clone(), entry.size()));
            found.insert(key);
        }
    }
    if found.len() != wanted.len() {
        let missing = wanted.difference(&found).cloned().collect::<Vec<_>>().join(", ");
        return Err(py_value_error(format!("Selected ZIP entries were not found: {missing}")));
    }

    let mut total_bytes = 0u64;
    let mut extracted = Vec::new();
    let mut created_paths: Vec<PathBuf> = Vec::new();
    for (index, name, declared_size) in indices {
        let relative = Path::new(&name);
        let destination = output_root.join(relative);
        ensure_no_linked_parents(&output_root, &destination)?;
        if let Some(parent) = destination.parent() {
            fs::create_dir_all(parent).map_err(py_io_error)?;
        }
        ensure_no_linked_parents(&output_root, &destination)?;
        let mut input = archive.by_index(index).map_err(py_value_error)?;
        let mut output = match OpenOptions::new().write(true).create_new(true).open(&destination) {
            Ok(file) => file,
            Err(error) => {
                for created in created_paths.iter().rev() { let _ = fs::remove_file(created); }
                return Err(py_io_error(error));
            }
        };
        created_paths.push(destination.clone());

        let mut bytes_written = 0u64;
        let mut buffer = vec![0u8; COPY_BUFFER_BYTES];
        loop {
            let count = match input.read(&mut buffer) {
                Ok(0) => break,
                Ok(count) => count,
                Err(error) => {
                    for created in created_paths.iter().rev() { let _ = fs::remove_file(created); }
                    return Err(py_io_error(error));
                }
            };
            bytes_written += count as u64;
            total_bytes += count as u64;
            if bytes_written > MAX_ENTRY_BYTES || total_bytes > MAX_TOTAL_BYTES {
                for created in created_paths.iter().rev() { let _ = fs::remove_file(created); }
                return Err(py_value_error("ZIP extraction exceeded the configured size limits."));
            }
            if let Err(error) = output.write_all(&buffer[..count]) {
                for created in created_paths.iter().rev() { let _ = fs::remove_file(created); }
                return Err(py_io_error(error));
            }
        }
        if bytes_written != declared_size {
            for created in created_paths.iter().rev() { let _ = fs::remove_file(created); }
            return Err(py_value_error(format!("Extracted size did not match the ZIP directory for {name}.")));
        }

        let row = PyDict::new_bound(py);
        row.set_item("name", name.clone())?;
        row.set_item("output", name)?;
        row.set_item("bytes", bytes_written)?;
        extracted.push(row);
    }

    let files = PyList::empty_bound(py);
    for row in extracted { files.append(row)?; }
    let result = PyDict::new_bound(py);
    result.set_item("success", true)?;
    result.set_item("provider", "KotoBridge ArchiveCore")?;
    result.set_item("operation", "extract-selected")?;
    result.set_item("files_extracted", files.len())?;
    result.set_item("total_bytes", total_bytes)?;
    result.set_item("output_folder", output_root.to_string_lossy().to_string())?;
    result.set_item("files", files)?;
    Ok(result)
}

#[pymodule]
fn _archive_native(_py: Python<'_>, module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(is_zip_archive, module)?)?;
    module.add_function(wrap_pyfunction!(inspect_zip, module)?)?;
    module.add_function(wrap_pyfunction!(extract_zip, module)?)?;
    module.add("IMPLEMENTATION", "Rust / in-process")?;
    Ok(())
}
