use std::{
    fs,
    path::{Path, PathBuf},
};

pub const CACHE_VERSION: &str = "v1";
const DXBC_MAGIC: &[u8; 4] = b"DXBC";
const MIN_DXBC_LEN: usize = 32;
const MAX_DXBC_LEN: usize = 4 << 20;

pub struct Hasher(u64);

impl Default for Hasher {
    fn default() -> Self {
        Self(0xcbf2_9ce4_8422_2325)
    }
}

impl Hasher {
    pub fn update(&mut self, bytes: &[u8]) {
        for &b in bytes {
            self.0 ^= u64::from(b);
            self.0 = self.0.wrapping_mul(0x0100_0000_01b3);
        }
        self.0 ^= 0xff;
        self.0 = self.0.wrapping_mul(0x0100_0000_01b3);
    }

    pub fn finish(self) -> u64 {
        self.0
    }
}

pub fn stage_hash(source: &[u8], names: (&[u8], &[u8]), flags: u32) -> u64 {
    let mut hasher = Hasher::default();
    hasher.update(CACHE_VERSION.as_bytes());
    hasher.update(source);
    hasher.update(names.0);
    hasher.update(names.1);
    hasher.update(&flags.to_le_bytes());
    hasher.finish()
}

pub fn cache_dir() -> PathBuf {
    if let Some(local) = std::env::var_os("LOCALAPPDATA").filter(|v| !v.is_empty()) {
        return PathBuf::from(local)
            .join("KYBG")
            .join("cache")
            .join("shaders")
            .join(CACHE_VERSION);
    }
    let temp = std::env::var_os("TEMP")
        .filter(|v| !v.is_empty())
        .map(PathBuf::from)
        .unwrap_or_else(std::env::temp_dir);
    temp.join("kybg-shader-cache").join(CACHE_VERSION)
}

pub fn valid_dxbc(bytes: &[u8]) -> bool {
    (MIN_DXBC_LEN..=MAX_DXBC_LEN).contains(&bytes.len()) && bytes.starts_with(DXBC_MAGIC)
}

pub fn read_cached(dir: &Path, hash: u64) -> Option<Vec<u8>> {
    let bytes = fs::read(dir.join(format!("{hash:016x}.dxbc"))).ok()?;
    valid_dxbc(&bytes).then_some(bytes)
}

pub fn write_cached(dir: &Path, hash: u64, bytes: &[u8]) {
    if !valid_dxbc(bytes) || fs::create_dir_all(dir).is_err() {
        return;
    }
    let tmp = dir.join(format!("{hash:016x}.{}.tmp", std::process::id()));
    let dst = dir.join(format!("{hash:016x}.dxbc"));
    if fs::write(&tmp, bytes).is_err() || fs::rename(&tmp, &dst).is_err() {
        let _ = fs::remove_file(&tmp);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fnv1a_hash_is_deterministic_and_sensitive() {
        let h1 = stage_hash(b"float4 main(){}", (b"main", b"vs_5_0"), 1 << 15);
        let h2 = stage_hash(b"float4 main(){}", (b"main", b"vs_5_0"), 1 << 15);
        let h3 = stage_hash(b"float4 main(){}", (b"main", b"ps_5_0"), 1 << 15);
        let h4 = stage_hash(b"float4 main(){}", (b"main", b"vs_5_0"), 0);
        assert_eq!(h1, h2);
        assert_ne!(h1, h3);
        assert_ne!(h1, h4);
    }

    #[test]
    fn dxbc_cache_roundtrip_and_validation() {
        let dir = std::env::temp_dir().join(format!(
            "kybg-shader-cache-test-{}-{:?}",
            std::process::id(),
            std::thread::current().id()
        ));
        let _ = fs::remove_dir_all(&dir);
        let hash = stage_hash(b"src", (b"vs", b"vs_5_0"), 1 << 15);
        assert_eq!(None, read_cached(&dir, hash));
        write_cached(&dir, hash, b"BAD!");
        assert_eq!(None, read_cached(&dir, hash));
        let mut dxbc = b"DXBC".to_vec();
        dxbc.resize(64, 0x5a);
        write_cached(&dir, hash, &dxbc);
        assert_eq!(Some(dxbc), read_cached(&dir, hash));
        assert!(cache_dir().ends_with(CACHE_VERSION));
        let _ = fs::remove_dir_all(&dir);
    }
}
