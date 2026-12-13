use flate2::{Compression, write::ZlibEncoder};
use ruzstd::encoding::{CompressionLevel, compress_to_vec};
use std::io::Write;

pub fn packet(raw: &[u8], codec: u16) -> Vec<u8> {
    let compressed = if codec == 1 {
        let mut stream = ZlibEncoder::new(Vec::new(), Compression::fast());
        stream.write_all(raw).unwrap();
        stream.finish().unwrap()
    } else {
        compress_to_vec(raw, CompressionLevel::Fastest)
    };
    let mut bytes = b"KTL1\x01\x00".to_vec();
    bytes.extend(codec.to_le_bytes());
    for value in [
        raw.len() as u32,
        compressed.len() as u32,
        crc32fast::hash(raw),
        0,
    ] {
        bytes.extend(value.to_le_bytes());
    }
    bytes.extend(compressed);
    bytes
}

pub fn wall(origin: [f32; 3], copies: u32) -> Vec<u8> {
    let mut data: Vec<_> = origin.into_iter().flat_map(f32::to_le_bytes).collect();
    for n in [1, 3, copies, 1, 1] {
        data.extend(n.to_le_bytes());
    }
    data.extend([0; 16]);
    for q in [[2000u16, 0, 0, 0], [2000, 4000, 0, 0], [2000, 0, 4000, 0]] {
        data.extend(q.into_iter().flat_map(u16::to_le_bytes));
    }
    for n in [0x80ffu16, 0x80ff, 0x80ff, 0] {
        data.extend(n.to_le_bytes());
    }
    for i in 0..copies {
        for delta in [if i == 0 { 0i32 } else { -2 }, 1, 1] {
            data.extend(delta.to_le_bytes());
        }
    }
    data.extend((-1i16).to_le_bytes());
    data.extend(1u16.to_le_bytes());
    for n in [1, 3, copies] {
        data.extend(n.to_le_bytes());
    }
    data.extend(4u16.to_le_bytes());
    data.extend(b"wall");
    data
}
