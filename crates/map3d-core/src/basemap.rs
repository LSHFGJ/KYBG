use crate::envelope::{Input, decompress};
use crate::{MAX_FILE, Result, require};
use std::ops::Range;

const MAX_DIM: u32 = 8192;
const MAX_RAW: usize = 64 << 20;

type MipSpan = (Range<usize>, u32);

pub struct Basemap {
    width: u32,
    height: u32,
    mip_levels: u16,
    bounds: [f32; 4],
    data: Vec<u8>,
    mips: Vec<MipSpan>,
}

fn max_mips(width: u32, height: u32) -> u16 {
    (width.max(height).trailing_zeros() + 1) as u16
}

fn mip_layout(width: u32, height: u32, mip_levels: u16) -> Result<(usize, Vec<MipSpan>)> {
    let mut mips = Vec::with_capacity(usize::from(mip_levels));
    let mut offset = 0usize;
    for level in 0..mip_levels {
        let w = (width >> level).max(1);
        let h = (height >> level).max(1);
        let pitch = w.div_ceil(4) * 8;
        let size = (pitch as usize) * (h.div_ceil(4) as usize);
        let end = offset.checked_add(size).ok_or(crate::Error::Format)?;
        require(end <= MAX_RAW)?;
        mips.push((offset..end, pitch));
        offset = end;
    }
    Ok((offset, mips))
}

impl Basemap {
    pub fn decode(data: &[u8]) -> Result<Self> {
        require(data.len() <= MAX_FILE)?;
        let mut input = Input(data);
        require(input.take(4)? == b"KBM1" && input.short()? == 1 && input.short()? == 1)?;
        let width = input.word()?;
        let height = input.word()?;
        require(
            (4..=MAX_DIM).contains(&width)
                && (4..=MAX_DIM).contains(&height)
                && width.is_power_of_two()
                && height.is_power_of_two(),
        )?;
        let mip_levels = input.short()?;
        let codec = input.short()?;
        require((1..=max_mips(width, height)).contains(&mip_levels) && (codec == 1 || codec == 2))?;
        let raw_bytes = input.count()?;
        let stored_bytes = input.count()?;
        let crc = input.word()?;
        let bounds = [
            input.float()?,
            input.float()?,
            input.float()?,
            input.float()?,
        ];
        require(input.word()? == 0 && bounds[2] > bounds[0] && bounds[3] > bounds[1])?;
        let (total, mips) = mip_layout(width, height, mip_levels)?;
        require(raw_bytes == total && stored_bytes == input.0.len())?;
        let raw = decompress(codec, input.0, total)?;
        require(crc32fast::hash(&raw) == crc)?;
        Ok(Self {
            width,
            height,
            mip_levels,
            bounds,
            data: raw,
            mips,
        })
    }

    pub fn width(&self) -> u32 {
        self.width
    }

    pub fn height(&self) -> u32 {
        self.height
    }

    pub fn mip_levels(&self) -> u16 {
        self.mip_levels
    }

    pub fn bounds(&self) -> [f32; 4] {
        self.bounds
    }

    pub fn data(&self) -> &[u8] {
        &self.data
    }

    pub fn mip_slice(&self, level: u16) -> Option<(&[u8], u32)> {
        let (range, pitch) = self.mips.get(usize::from(level))?;
        Some((&self.data[range.clone()], *pitch))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Error;
    use flate2::{Compression, write::ZlibEncoder};
    use ruzstd::encoding::{CompressionLevel, compress_to_vec};
    use std::io::Write;

    fn pack(meta: (u16, u16), bounds: [f32; 4], raw: &[u8]) -> Vec<u8> {
        let (codec, mips) = meta;
        let compressed = if codec == 1 {
            let mut enc = ZlibEncoder::new(Vec::new(), Compression::fast());
            enc.write_all(raw).unwrap();
            enc.finish().unwrap()
        } else {
            compress_to_vec(raw, CompressionLevel::Fastest)
        };
        let mut out = b"KBM1\x01\x00\x01\x00".to_vec();
        for w in [8u32, 8] {
            out.extend(w.to_le_bytes());
        }
        for s in [mips, codec] {
            out.extend(s.to_le_bytes());
        }
        for w in [
            raw.len() as u32,
            compressed.len() as u32,
            crc32fast::hash(raw),
        ] {
            out.extend(w.to_le_bytes());
        }
        for f in bounds {
            out.extend(f.to_le_bytes());
        }
        out.extend(0u32.to_le_bytes());
        out.extend(compressed);
        out
    }

    #[test]
    fn decodes_valid_zlib_and_zstd_mip_chains() {
        let raw = vec![0xAA; 32 + 8 + 8 + 8];
        for codec in [1, 2] {
            let pkt = pack((codec, 4), [-55., -55., 1075., 1075.], &raw);
            let bm = Basemap::decode(&pkt).unwrap();
            assert_eq!((8, 8, 4), (bm.width(), bm.height(), bm.mip_levels()));
            assert_eq!([-55., -55., 1075., 1075.], bm.bounds());
            assert_eq!(Some((&raw[0..32], 16)), bm.mip_slice(0));
            assert_eq!(Some((&raw[32..40], 8)), bm.mip_slice(1));
            assert_eq!(Some((&raw[48..56], 8)), bm.mip_slice(3));
            assert!(bm.mip_slice(4).is_none());
        }
    }

    #[test]
    fn rejects_invalid_headers_and_checksums() {
        let raw = vec![0x55; 56];
        let valid = pack((1, 4), [0., 0., 8160., 8160.], &raw);
        let mut bad_magic = valid.clone();
        bad_magic[0] = b'X';
        assert_eq!(Some(Error::Format), Basemap::decode(&bad_magic).err());
        let bad_bounds = pack((1, 4), [10., 0., 10., 100.], &raw);
        assert_eq!(Some(Error::Format), Basemap::decode(&bad_bounds).err());
        let bad_mips = pack((1, 5), [0., 0., 8160., 8160.], &raw);
        assert_eq!(Some(Error::Format), Basemap::decode(&bad_mips).err());
        let mut bad_crc = valid.clone();
        bad_crc[28] ^= 1;
        assert_eq!(Some(Error::Format), Basemap::decode(&bad_crc).err());
        let mut bad_reserved = valid;
        bad_reserved[48] = 1;
        assert_eq!(Some(Error::Format), Basemap::decode(&bad_reserved).err());
    }
}
