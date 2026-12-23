use super::*;
use crate::shader_cache;
use std::{ffi::CStr, path::Path, sync::OnceLock};
use windows::{
    Win32::Graphics::Direct3D::Fxc::{D3DCOMPILE_OPTIMIZATION_LEVEL3, D3DCompile},
    core::PCSTR,
};

const GEOMETRY: &[u8] = include_bytes!("geometry.hlsl");
const SURFACE: &[u8] = include_bytes!("surface.hlsl");
const STAGE_COUNT: usize = 9;

struct Stage {
    source: &'static [u8],
    entry: &'static CStr,
    profile: &'static CStr,
}

const STAGES: [Stage; STAGE_COUNT] = [
    Stage {
        source: GEOMETRY,
        entry: c"meshVS",
        profile: c"vs_5_0",
    },
    Stage {
        source: GEOMETRY,
        entry: c"meshPS",
        profile: c"ps_5_0",
    },
    Stage {
        source: SURFACE,
        entry: c"screenVS",
        profile: c"vs_5_0",
    },
    Stage {
        source: SURFACE,
        entry: c"aoPS",
        profile: c"ps_5_0",
    },
    Stage {
        source: SURFACE,
        entry: c"shadePS",
        profile: c"ps_5_0",
    },
    Stage {
        source: GEOMETRY,
        entry: c"lineVS",
        profile: c"vs_5_0",
    },
    Stage {
        source: GEOMETRY,
        entry: c"linePS",
        profile: c"ps_5_0",
    },
    Stage {
        source: GEOMETRY,
        entry: c"markerVS",
        profile: c"vs_5_0",
    },
    Stage {
        source: GEOMETRY,
        entry: c"markerPS",
        profile: c"ps_5_0",
    },
];

static BYTECODE: OnceLock<[Vec<u8>; STAGE_COUNT]> = OnceLock::new();

fn compile(source: &[u8], entry: &CStr, profile: &CStr) -> Win<ID3DBlob> {
    let mut blob = None;
    let mut errors = None;
    // SAFETY: D3DCompile synchronously consumes the slice and terminated names.
    unsafe {
        D3DCompile(
            source.as_ptr().cast(),
            source.len(),
            PCSTR::null(),
            None,
            None,
            PCSTR(entry.as_ptr().cast()),
            PCSTR(profile.as_ptr().cast()),
            D3DCOMPILE_OPTIMIZATION_LEVEL3,
            0,
            &mut blob,
            Some(&mut errors),
        )?;
    }
    required(blob)
}

fn code(blob: &ID3DBlob) -> &[u8] {
    // SAFETY: the owned compiler blob stays alive for the lifetime of this slice.
    unsafe { std::slice::from_raw_parts(blob.GetBufferPointer().cast(), blob.GetBufferSize()) }
}

fn load_or_compile(stage: &Stage, dir: &Path) -> Win<Vec<u8>> {
    let hash = shader_cache::stage_hash(
        stage.source,
        (stage.entry.to_bytes(), stage.profile.to_bytes()),
        D3DCOMPILE_OPTIMIZATION_LEVEL3,
    );
    if let Some(bytes) = shader_cache::read_cached(dir, hash) {
        return Ok(bytes);
    }
    let blob = compile(stage.source, stage.entry, stage.profile)?;
    let bytes = code(&blob).to_vec();
    shader_cache::write_cached(dir, hash, &bytes);
    Ok(bytes)
}

fn build_all_stages() -> Win<[Vec<u8>; STAGE_COUNT]> {
    let dir = shader_cache::cache_dir();
    let dir_ref = dir.as_path();
    let mut out: [Option<Win<Vec<u8>>>; STAGE_COUNT] = std::array::from_fn(|_| None);
    std::thread::scope(|s| {
        let handles: Vec<_> = STAGES
            .iter()
            .map(|stage| s.spawn(move || load_or_compile(stage, dir_ref)))
            .collect();
        for (slot, handle) in out.iter_mut().zip(handles) {
            let joined = handle
                .join()
                .unwrap_or_else(|_| Err(windows::core::Error::from(E_FAIL)));
            *slot = Some(joined);
        }
    });
    let mut built = Vec::with_capacity(STAGE_COUNT);
    for slot in out {
        built.push(slot.ok_or_else(|| windows::core::Error::from(E_FAIL))??);
    }
    Ok(built.try_into().unwrap())
}

fn cached_stages() -> Win<&'static [Vec<u8>; STAGE_COUNT]> {
    if let Some(stages) = BYTECODE.get() {
        return Ok(stages);
    }
    let built = build_all_stages()?;
    Ok(BYTECODE.get_or_init(|| built))
}

fn vertex(device: &ID3D11Device, bytecode: &[u8]) -> Win<ID3D11VertexShader> {
    let mut shader = None;
    unsafe { device.CreateVertexShader(bytecode, None, Some(&mut shader))? };
    required(shader)
}

fn pixel(device: &ID3D11Device, bytecode: &[u8]) -> Win<ID3D11PixelShader> {
    let mut shader = None;
    unsafe { device.CreatePixelShader(bytecode, None, Some(&mut shader))? };
    required(shader)
}

pub struct Shaders {
    pub mesh: ID3D11VertexShader,
    pub surface: ID3D11PixelShader,
    pub screen: ID3D11VertexShader,
    pub ao: ID3D11PixelShader,
    pub shade: ID3D11PixelShader,
    pub trail: ID3D11VertexShader,
    pub line: ID3D11PixelShader,
    pub marker: ID3D11VertexShader,
    pub dot: ID3D11PixelShader,
}

impl Shaders {
    pub fn new(device: &ID3D11Device) -> Win<Self> {
        let s = cached_stages()?;
        Ok(Self {
            mesh: vertex(device, &s[0])?,
            surface: pixel(device, &s[1])?,
            screen: vertex(device, &s[2])?,
            ao: pixel(device, &s[3])?,
            shade: pixel(device, &s[4])?,
            trail: vertex(device, &s[5])?,
            line: pixel(device, &s[6])?,
            marker: vertex(device, &s[7])?,
            dot: pixel(device, &s[8])?,
        })
    }
}

#[test]
fn compile_all_stages() {
    for stage in &STAGES {
        compile(stage.source, stage.entry, stage.profile).unwrap();
    }
}
