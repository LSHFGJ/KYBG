use super::invalid;
use filmcraft_isobmff::{HevcConfig, HevcNalArray};
use muxide::codec::{AnnexBNalIter, h265::hevc_nal_type};
use std::io;

#[derive(Clone, PartialEq, Eq)]
pub(super) struct Configuration {
    sets: [Vec<u8>; 3],
}

pub(super) struct Sample {
    pub data: Vec<u8>,
    pub configuration: Option<Configuration>,
    pub idr: bool,
}

impl Configuration {
    pub fn hevc(&self) -> Result<HevcConfig, io::Error> {
        let sps = &self.sets[1];
        let rbsp = unescape(sps.get(2..).ok_or_else(|| invalid("invalid SPS"))?);
        if rbsp.len() < 13 {
            return Err(invalid("short SPS"));
        }
        let profile = rbsp[1];
        let bit_depth = match profile & 31 {
            1 => 8,
            2 => 10,
            _ => return Err(invalid("expected HEVC Main or Main10 profile")),
        };
        let compatibility = u32::from_be_bytes(rbsp[2..6].try_into().unwrap());
        let mut constraint = [0u8; 8];
        constraint[2..].copy_from_slice(&rbsp[6..12]);
        let arrays = self
            .sets
            .iter()
            .enumerate()
            .map(|(i, nal)| HevcNalArray {
                completeness: true,
                nal_type: 32 + i as u8,
                nalus: vec![nal.clone()],
            })
            .collect();
        Ok(HevcConfig {
            general_profile_space: profile >> 6,
            general_tier_flag: profile & 32 != 0,
            general_profile_idc: profile & 31,
            general_profile_compatibility_flags: compatibility,
            general_constraint_indicator_flags: u64::from_be_bytes(constraint),
            general_level_idc: rbsp[12],
            chroma_format_idc: 1,
            bit_depth_luma: bit_depth,
            bit_depth_chroma: bit_depth,
            num_temporal_layers: ((rbsp[0] >> 1) & 7) + 1,
            temporal_id_nested: rbsp[0] & 1 != 0,
            length_size: 4,
            arrays,
            ..Default::default()
        })
    }
}

fn unescape(data: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(data.len());
    let mut zeros = 0;
    for &byte in data {
        if zeros >= 2 && byte == 3 {
            zeros = 0;
            continue;
        }
        out.push(byte);
        zeros = if byte == 0 { zeros + 1 } else { 0 };
    }
    out
}

pub(super) fn convert(data: &[u8]) -> Result<Sample, io::Error> {
    let mut sets: [Option<Vec<u8>>; 3] = [None, None, None];
    let mut output = Vec::new();
    let mut idr = false;
    let mut vcl = false;
    for nal in AnnexBNalIter::new(data) {
        if nal.len() < 2 {
            return Err(invalid("invalid HEVC NAL"));
        }
        let ty = hevc_nal_type(nal);
        if (32..=34).contains(&ty) {
            if nal.len() > u16::MAX as usize {
                return Err(invalid("parameter set too large"));
            }
            sets[(ty - 32) as usize] = Some(nal.to_vec());
            continue;
        }
        if ty <= 31 {
            vcl = true;
        }
        if ty == 19 || ty == 20 {
            idr = true;
        }
        let len = u32::try_from(nal.len()).map_err(|_| invalid("NAL too large"))?;
        output.extend_from_slice(&len.to_be_bytes());
        output.extend_from_slice(nal);
    }
    if !vcl {
        return Err(invalid("packet has no HEVC picture"));
    }
    let configuration = match sets {
        [Some(vps), Some(sps), Some(pps)] => Some(Configuration {
            sets: [vps, sps, pps],
        }),
        [None, None, None] => None,
        _ => return Err(invalid("incomplete HEVC parameter sets")),
    };
    Ok(Sample {
        data: output,
        configuration,
        idr,
    })
}
