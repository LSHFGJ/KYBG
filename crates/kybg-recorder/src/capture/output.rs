use super::Result;
use std::{fs::File, io, path::Path};
use tempfile::NamedTempFile;

pub(super) fn publish(output: &Path, write: impl FnOnce(File) -> Result<()>) -> Result<()> {
    if output.try_exists()? {
        return Err(io::Error::from(io::ErrorKind::AlreadyExists).into());
    }
    let dir = output.parent().filter(|path| !path.as_os_str().is_empty());
    let temporary = NamedTempFile::new_in(dir.unwrap_or_else(|| Path::new(".")))?;
    write(temporary.as_file().try_clone()?)?;
    temporary
        .persist_noclobber(output)
        .map_err(|error| error.error)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::io::Write;

    #[test]
    fn failed_recording_discards_the_partial_file() {
        let dir = tempfile::tempdir().unwrap();
        let target = dir.path().join("clip.mp4");
        let result = publish(&target, |mut file| {
            file.write_all(b"partial")?;
            Err("capture interrupted".into())
        });
        assert!(result.is_err());
        assert_eq!(0, fs::read_dir(dir.path()).unwrap().count());
    }

    #[test]
    fn competing_publication_preserves_the_winner() {
        let dir = tempfile::tempdir().unwrap();
        let target = dir.path().join("clip.mp4");
        let result = publish(&target, |mut file| {
            file.write_all(b"later recording")?;
            fs::write(&target, b"first recording")?;
            Ok(())
        });
        assert!(result.is_err());
        assert_eq!(b"first recording".as_slice(), fs::read(&target).unwrap());
        assert_eq!(1, fs::read_dir(dir.path()).unwrap().count());
    }
}
