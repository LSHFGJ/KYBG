use super::Result;
use std::{fs::File, io, path::Path};
use tempfile::{NamedTempFile, TempPath};

pub(super) fn publish(
    output: &Path,
    supervised: bool,
    write: impl FnOnce(File) -> Result<()>,
) -> Result<()> {
    if output.try_exists()? {
        return Err(io::Error::from(io::ErrorKind::AlreadyExists).into());
    }
    let temporary = temporary_output(output, supervised)?;
    write(temporary.as_file().try_clone()?)?;
    temporary
        .persist_noclobber(output)
        .map_err(|error| error.error)?;
    Ok(())
}

fn temporary_output(output: &Path, supervised: bool) -> Result<NamedTempFile> {
    if supervised {
        let partial = std::path::absolute(output.with_extension("partial"))?;
        let file = File::create_new(&partial)?;
        return Ok(NamedTempFile::from_parts(
            file,
            TempPath::try_from_path(partial)?,
        ));
    }
    let dir = output.parent().filter(|path| !path.as_os_str().is_empty());
    Ok(NamedTempFile::new_in(
        dir.unwrap_or_else(|| Path::new(".")),
    )?)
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
        let result = publish(&target, true, |mut file| {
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
        let result = publish(&target, false, |mut file| {
            file.write_all(b"later recording")?;
            fs::write(&target, b"first recording")?;
            Ok(())
        });
        assert!(result.is_err());
        assert_eq!(b"first recording".as_slice(), fs::read(&target).unwrap());
        assert_eq!(1, fs::read_dir(dir.path()).unwrap().count());
    }

    #[test]
    fn existing_supervised_partial_is_preserved() {
        let dir = tempfile::tempdir().unwrap();
        let target = dir.path().join("clip.mp4");
        let partial = target.with_extension("partial");
        fs::write(&partial, b"owned by another writer").unwrap();
        assert!(publish(&target, true, |_| Ok(())).is_err());
        assert_eq!(
            b"owned by another writer",
            fs::read(&partial).unwrap().as_slice()
        );
        assert!(!target.exists());
    }
}
