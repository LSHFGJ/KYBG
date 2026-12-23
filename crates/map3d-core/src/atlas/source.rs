use crate::{Error, MAX_FILE, Result, require};
use std::{
    fs::File,
    io::Read,
    path::{Component, Path, PathBuf},
};

pub struct Source {
    root: PathBuf,
    pub(super) map: String,
    pub(super) variant: String,
}

impl Source {
    pub fn new(root: &Path, map: &str, variant: &str) -> Self {
        Self {
            root: root.into(),
            map: map.into(),
            variant: variant.into(),
        }
    }

    pub(super) fn validate(&mut self) -> Result<()> {
        let valid = !self.map.is_empty()
            && self
                .map
                .bytes()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-');
        let variant = matches!(
            self.variant.as_str(),
            "packed" | "exact" | "zstd" | "exact_zstd"
        );
        if !valid || !variant || self.root.components().any(|p| p == Component::ParentDir) {
            return Err(Error::Invalid);
        }
        self.root = self.root.canonicalize().map_err(|_| Error::Io)?;
        Ok(())
    }

    fn read_canonical(&self, canonical: PathBuf) -> Result<Vec<u8>> {
        if !canonical.starts_with(&self.root) {
            return Err(Error::Invalid);
        }
        let file = File::open(canonical).map_err(|_| Error::Io)?;
        let cap = file
            .metadata()
            .map_or(0, |m| m.len().min(MAX_FILE as u64) as usize);
        let mut data = Vec::with_capacity(cap);
        file.take((MAX_FILE + 1) as u64)
            .read_to_end(&mut data)
            .map_err(|_| Error::Io)?;
        require(data.len() <= MAX_FILE)?;
        Ok(data)
    }

    pub(super) fn read(&self, path: &Path) -> Result<Vec<u8>> {
        let canonical = self.root.join(path).canonicalize().map_err(|_| Error::Io)?;
        self.read_canonical(canonical)
    }

    pub(super) fn read_optional(&self, path: &Path) -> Result<Option<Vec<u8>>> {
        match self.root.join(path).canonicalize() {
            Ok(canonical) => self.read_canonical(canonical).map(Some),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
            Err(_) => Err(Error::Io),
        }
    }
}
