use super::super::Size;
use super::{ColorProfile, Encoding, Result, check, session::Session};
use mini_nvcodec::{NvencApiVersion, guids::*, nvenc_sys::*};
use std::num::NonZeroU32;

#[path = "config/bitrate.rs"]
mod bitrate;

pub(super) fn initialize(session: &mut Session, encoding: Encoding, fps: u32) -> Result<()> {
    let v = session.version;
    let mut preset: NV_ENC_PRESET_CONFIG = unsafe { std::mem::zeroed() };
    preset.version = v.preset_config_ver();
    preset.presetCfg.version = v.config_ver();
    check(
        unsafe {
            (session
                .api
                .functions
                .nvEncGetEncodePresetConfigEx
                .expect("validated NVENC function"))(
                session.handle,
                NV_ENC_CODEC_HEVC_GUID,
                NV_ENC_PRESET_P4_GUID,
                NV_ENC_TUNING_INFO::LOW_LATENCY,
                &mut preset,
            )
        },
        "get HEVC low-latency preset",
    )?;
    let mut config = preset.presetCfg;
    config.version = v.config_ver();
    config.profileGUID = match encoding.profile {
        ColorProfile::Sdr => NV_ENC_HEVC_PROFILE_MAIN_GUID,
        ColorProfile::Hdr => NV_ENC_HEVC_PROFILE_MAIN10_GUID,
    };
    configure_pipeline(&mut config, (&encoding.size, encoding.bitrate_mbps), fps);
    configure_hevc(&mut config, v, (fps, encoding.profile));
    initialize_encoder(session, (&encoding.size, fps), &mut config)?;
    session.create_bitstream()
}

fn configure_pipeline(config: &mut NV_ENC_CONFIG, settings: (&Size, Option<NonZeroU32>), fps: u32) {
    config.frameIntervalP = 1;
    config.gopLength = fps.saturating_mul(2).max(1);
    configure_rate_control(&mut config.rcParams, settings, fps);
}

fn configure_rate_control(
    rc: &mut NV_ENC_RC_PARAMS,
    settings: (&Size, Option<NonZeroU32>),
    fps: u32,
) {
    let (size, bitrate_mbps) = settings;
    let (average, peak) = bitrate::rates((size.width, size.height), fps, bitrate_mbps);
    rc.rateControlMode = NV_ENC_PARAMS_RC_MODE::VBR;
    rc.averageBitRate = average;
    rc.maxBitRate = peak;
    rc.targetQuality = 0;
    rc.targetQualityLSB = 0;
    rc.multiPass = NV_ENC_MULTI_PASS::DISABLED;
    rc.set_enableExtLookahead(0);
    rc.set_enableLookahead(0);
    rc.lookaheadDepth = 0;
}

fn initialize_encoder(
    session: &mut Session,
    dimensions: (&Size, u32),
    config: &mut NV_ENC_CONFIG,
) -> Result<()> {
    let (size, fps) = dimensions;
    let v = session.version;
    let mut params: NV_ENC_INITIALIZE_PARAMS = unsafe { std::mem::zeroed() };
    params.version = v.initialize_params_ver();
    params.encodeGUID = NV_ENC_CODEC_HEVC_GUID;
    params.presetGUID = NV_ENC_PRESET_P4_GUID;
    params.encodeWidth = size.width;
    params.encodeHeight = size.height;
    params.darWidth = size.width;
    params.darHeight = size.height;
    params.frameRateNum = fps;
    params.frameRateDen = 1;
    params.enablePTD = 1;
    params.tuningInfo = NV_ENC_TUNING_INFO::LOW_LATENCY;
    params.encodeConfig = config;
    check(
        unsafe {
            (session
                .api
                .functions
                .nvEncInitializeEncoder
                .expect("validated NVENC function"))(session.handle, &mut params)
        },
        "initialize HEVC encoder; adapter, format or extent may be unsupported",
    )?;
    Ok(())
}

fn configure_hevc(
    config: &mut NV_ENC_CONFIG,
    version: NvencApiVersion,
    settings: (u32, ColorProfile),
) {
    let (fps, profile) = settings;
    let hevc = unsafe { &mut config.encodeCodecConfig.hevcConfig };
    hevc.idrPeriod = fps.saturating_mul(2).max(1);
    hevc.set_repeatSPSPPS(1);
    hevc.set_disableSPSPPS(0);
    hevc.set_chromaFormatIDC(1);
    let hdr = matches!(profile, ColorProfile::Hdr);
    if version >= NvencApiVersion::V12_2 {
        hevc.set_pixelBitDepthMinus8(0);
        let depth = if hdr {
            NV_ENC_BIT_DEPTH::DEPTH_10
        } else {
            NV_ENC_BIT_DEPTH::DEPTH_8
        };
        hevc.inputBitDepth = depth;
        hevc.outputBitDepth = depth;
    } else {
        hevc.set_pixelBitDepthMinus8(if hdr { 2 } else { 0 });
    }
    let vui = &mut hevc.hevcVUIParameters;
    vui.videoSignalTypePresentFlag = 1;
    vui.videoFullRangeFlag = 0;
    vui.colourDescriptionPresentFlag = 1;
    if hdr {
        vui.colourPrimaries = NV_ENC_VUI_COLOR_PRIMARIES::BT2020;
        vui.transferCharacteristics = NV_ENC_VUI_TRANSFER_CHARACTERISTIC::SMPTE2084;
        vui.colourMatrix = NV_ENC_VUI_MATRIX_COEFFS::BT2020_NCL;
    } else {
        vui.colourPrimaries = NV_ENC_VUI_COLOR_PRIMARIES::BT709;
        vui.transferCharacteristics = NV_ENC_VUI_TRANSFER_CHARACTERISTIC::BT709;
        vui.colourMatrix = NV_ENC_VUI_MATRIX_COEFFS::BT709;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pipeline_overrides_preset_with_low_latency_vbr() {
        let mut config: NV_ENC_CONFIG = unsafe { std::mem::zeroed() };
        config.rcParams.targetQuality = 22;
        config.rcParams.targetQualityLSB = 128;
        config.rcParams.set_enableLookahead(1);
        config.rcParams.set_enableExtLookahead(1);
        config.rcParams.lookaheadDepth = 32;
        configure_pipeline(
            &mut config,
            (
                &Size {
                    width: 3840,
                    height: 2160,
                },
                None,
            ),
            60,
        );
        let rc = &config.rcParams;
        assert_eq!(1, config.frameIntervalP);
        assert_eq!(120, config.gopLength);
        assert_eq!(NV_ENC_PARAMS_RC_MODE::VBR, rc.rateControlMode);
        assert_eq!((22_000_000, 35_200_000), (rc.averageBitRate, rc.maxBitRate));
        assert_eq!((0, 0), (rc.targetQuality, rc.targetQualityLSB));
        assert_eq!(NV_ENC_MULTI_PASS::DISABLED, rc.multiPass);
        assert_eq!(
            (0, 0, 0),
            (
                rc.enableLookahead(),
                rc.enableExtLookahead(),
                rc.lookaheadDepth
            )
        );
    }

    #[test]
    fn pipeline_uses_explicit_average_bitrate() {
        let mut config: NV_ENC_CONFIG = unsafe { std::mem::zeroed() };
        let size = Size {
            width: 1920,
            height: 1080,
        };
        configure_pipeline(&mut config, (&size, NonZeroU32::new(4)), 30);
        assert_eq!(NV_ENC_PARAMS_RC_MODE::VBR, config.rcParams.rateControlMode);
        assert_eq!(
            (4_000_000, 6_400_000),
            (config.rcParams.averageBitRate, config.rcParams.maxBitRate)
        );
    }
}
