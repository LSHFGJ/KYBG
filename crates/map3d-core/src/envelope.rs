use crate::{Error::Format, MAX_FILE, Point, Result, require};
use flate2::{Decompress, FlushDecompress, Status};
use ruzstd::decoding::StreamingDecoder;
use std::io::Read;

const MAX_RAW: usize = 128 << 20;

pub struct Input<'a>(pub &'a [u8]);

impl<'a> Input<'a> {
    pub fn take(&mut self, n: usize) -> Result<&'a [u8]> {
        self.0.split_off(..n).ok_or(Format)
    }

    pub fn short(&mut self) -> Result<u16> {
        Ok(u16::from_le_bytes(
            self.take(2)?.try_into().map_err(|_| Format)?,
        ))
    }

    pub fn word(&mut self) -> Result<u32> {
        Ok(u32::from_le_bytes(
            self.take(4)?.try_into().map_err(|_| Format)?,
        ))
    }

    pub fn count(&mut self) -> Result<usize> {
        Ok(self.word()? as usize)
    }

    pub fn float(&mut self) -> Result<f32> {
        let v = f32::from_bits(self.word()?);
        require(v.is_finite())?;
        Ok(v)
    }

    pub fn point(&mut self) -> Result<Point> {
        Ok([self.float()?, self.float()?, self.float()?])
    }
}

fn zlib(src: &[u8], dst: &mut [u8]) -> Result<()> {
    let mut stream = Decompress::new(true);
    let status = stream
        .decompress(src, dst, FlushDecompress::Finish)
        .map_err(|_| Format)?;
    require(
        status == Status::StreamEnd
            && stream.total_in() == src.len() as u64
            && stream.total_out() == dst.len() as u64,
    )
}

fn zstd(src: &[u8], dst: &mut [u8]) -> Result<()> {
    let mut stream =
        StreamingDecoder::new_with_max_window_size(src, MAX_RAW as u64).map_err(|_| Format)?;
    let expected = stream.decoder.content_size();
    require(expected == 0 || expected == dst.len() as u64)?;
    stream.read_exact(dst).map_err(|_| Format)?;
    require(matches!(stream.read(&mut [0]), Ok(0)) && stream.get_ref().is_empty())?;
    let decoder = stream.into_frame_decoder();
    if let Some(stored) = decoder.get_checksum_from_data() {
        require(decoder.get_calculated_checksum() == Some(stored))?;
    }
    Ok(())
}

pub(crate) fn decompress(codec: u16, src: &[u8], len: usize) -> Result<Vec<u8>> {
    let decode = match codec {
        1 => zlib,
        2 => zstd,
        _ => return Err(Format),
    };
    let mut raw = vec![0; len];
    decode(src, &mut raw)?;
    Ok(raw)
}

pub fn inflate(data: &[u8]) -> Result<Vec<u8>> {
    let mut header = Input(data);
    require(data.len() <= MAX_FILE && header.take(4)? == b"KTL1" && header.short()? == 1)?;
    let codec = header.short()?;
    require(codec == 1 || codec == 2)?;
    let len = header.count()?;
    let compressed = header.count()?;
    let crc = header.word()?;
    require(header.word()? == 0 && compressed == header.0.len() && (32..=MAX_RAW).contains(&len))?;
    let raw = decompress(codec, header.0, len)?;
    require(crc32fast::hash(&raw) == crc)?;
    Ok(raw)
}
