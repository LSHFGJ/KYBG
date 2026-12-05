use std::io;

/// Maximum allowed wire frame payload size in bytes.
pub const MAX_FRAME_LEN: usize = 65_536;

fn read_header<R: io::Read>(reader: &mut R) -> io::Result<Option<usize>> {
    let mut buf = [0u8; 4];
    let mut offset = 0usize;

    while offset < buf.len() {
        match reader.read(&mut buf[offset..]) {
            Ok(0) if offset == 0 => return Ok(None),
            Ok(0) => {
                return Err(io::Error::new(
                    io::ErrorKind::UnexpectedEof,
                    "truncated frame header",
                ));
            }
            Ok(n) => offset += n,
            Err(err) if err.kind() == io::ErrorKind::Interrupted => {}
            Err(err) => return Err(err),
        }
    }

    let len = u32::from_le_bytes(buf) as usize;
    if len == 0 || len > MAX_FRAME_LEN {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "frame length out of bounds",
        ));
    }

    Ok(Some(len))
}

/// Reads one length-prefixed frame, returning `Ok(None)` on clean EOF at a boundary.
pub fn read_frame<R: io::Read>(reader: &mut R) -> io::Result<Option<Vec<u8>>> {
    let Some(len) = read_header(reader)? else {
        return Ok(None);
    };
    let mut payload = vec![0u8; len];
    reader.read_exact(&mut payload)?;
    Ok(Some(payload))
}

/// Writes one length-prefixed frame with a 4-byte little-endian unsigned length header.
pub fn write_frame<W: io::Write>(writer: &mut W, data: &[u8]) -> io::Result<()> {
    if data.is_empty() || data.len() > MAX_FRAME_LEN {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "frame length out of bounds",
        ));
    }
    let header = (data.len() as u32).to_le_bytes();
    writer.write_all(&header)?;
    writer.write_all(data)?;
    writer.flush()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    struct ChunkedReader {
        data: Vec<u8>,
        pos: usize,
        max_chunk: usize,
        interrupt_once: bool,
    }

    impl ChunkedReader {
        fn new(data: Vec<u8>, max_chunk: usize) -> Self {
            Self {
                data,
                pos: 0,
                max_chunk,
                interrupt_once: false,
            }
        }
    }

    impl io::Read for ChunkedReader {
        fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
            if self.interrupt_once {
                self.interrupt_once = false;
                return Err(io::Error::new(io::ErrorKind::Interrupted, "interrupted"));
            }
            if self.pos >= self.data.len() {
                return Ok(0);
            }
            let remaining = self.data.len() - self.pos;
            let n = remaining.min(buf.len()).min(self.max_chunk);
            buf[..n].copy_from_slice(&self.data[self.pos..self.pos + n]);
            self.pos += n;
            Ok(n)
        }
    }

    #[test]
    fn roundtrip_and_eof() {
        let mut wire = Vec::new();
        write_frame(&mut wire, b"hello").unwrap();
        write_frame(&mut wire, b"world").unwrap();

        let mut cursor = Cursor::new(wire);
        assert_eq!(
            read_frame(&mut cursor).unwrap().as_deref(),
            Some(&b"hello"[..])
        );
        assert_eq!(
            read_frame(&mut cursor).unwrap().as_deref(),
            Some(&b"world"[..])
        );
        assert_eq!(read_frame(&mut cursor).unwrap(), None);
    }

    #[test]
    fn partial_reads_and_interrupted() {
        let mut wire = Vec::new();
        write_frame(&mut wire, b"{\"version\":1}").unwrap();

        let mut reader = ChunkedReader::new(wire, 1);
        reader.interrupt_once = true;
        let frame = read_frame(&mut reader).unwrap().unwrap();
        assert_eq!(frame, b"{\"version\":1}");
        assert_eq!(read_frame(&mut reader).unwrap(), None);
    }

    #[test]
    fn rejects_zero_and_oversize_frames() {
        let mut zero_header = Cursor::new(0u32.to_le_bytes());
        let err = read_frame(&mut zero_header).unwrap_err();
        assert_eq!(err.kind(), io::ErrorKind::InvalidData);

        let too_large = ((MAX_FRAME_LEN as u32) + 1).to_le_bytes();
        let mut oversize_header = Cursor::new(too_large);
        let err = read_frame(&mut oversize_header).unwrap_err();
        assert_eq!(err.kind(), io::ErrorKind::InvalidData);

        let mut sink = Vec::new();
        assert_eq!(
            write_frame(&mut sink, &[]).unwrap_err().kind(),
            io::ErrorKind::InvalidInput
        );
        let big = vec![b'a'; MAX_FRAME_LEN + 1];
        assert_eq!(
            write_frame(&mut sink, &big).unwrap_err().kind(),
            io::ErrorKind::InvalidInput
        );
    }

    #[test]
    fn accepts_max_frame_len_and_rejects_truncated() {
        let max_payload = vec![b'x'; MAX_FRAME_LEN];
        let mut wire = Vec::new();
        write_frame(&mut wire, &max_payload).unwrap();
        assert_eq!(
            read_frame(&mut Cursor::new(wire)).unwrap(),
            Some(max_payload)
        );

        let mut short_header = Cursor::new([1u8, 0]);
        assert_eq!(
            read_frame(&mut short_header).unwrap_err().kind(),
            io::ErrorKind::UnexpectedEof
        );

        let mut short_payload = Cursor::new([4u8, 0, 0, 0, b'a', b'b']);
        assert_eq!(
            read_frame(&mut short_payload).unwrap_err().kind(),
            io::ErrorKind::UnexpectedEof
        );
    }
}
