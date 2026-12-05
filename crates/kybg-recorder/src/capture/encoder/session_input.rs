use super::*;

impl Session {
    pub(super) fn register(&mut self, texture: &ID3D11Texture2D) -> Result<()> {
        if self
            .texture
            .as_ref()
            .is_some_and(|current| current == texture)
        {
            return Ok(());
        }
        self.unregister()?;
        self.texture = Some(texture.clone());
        let mut reg: NV_ENC_REGISTER_RESOURCE = unsafe { std::mem::zeroed() };
        reg.version = self.version.register_resource_ver();
        reg.resourceType = NV_ENC_INPUT_RESOURCE_TYPE::DIRECTX;
        reg.width = self.width;
        reg.height = self.height;
        reg.resourceToRegister = texture.as_raw();
        reg.bufferFormat = NV_ENC_BUFFER_FORMAT::YUV420_10BIT;
        reg.bufferUsage = NV_ENC_BUFFER_USAGE::INPUT_IMAGE;
        check(
            unsafe {
                (self
                    .api
                    .functions
                    .nvEncRegisterResource
                    .expect("validated NVENC function"))(self.handle, &mut reg)
            },
            "register P010 texture",
        )?;
        self.registered = reg.registeredResource;
        if self.registered.is_null() {
            self.quarantined = true;
            return Err("NVENC returned a null registered resource; session quarantined".into());
        }
        Ok(())
    }

    pub(super) fn map(&mut self) -> Result<()> {
        let mut map: NV_ENC_MAP_INPUT_RESOURCE = unsafe { std::mem::zeroed() };
        map.version = self.version.map_input_resource_ver();
        map.registeredResource = self.registered;
        check(
            unsafe {
                (self
                    .api
                    .functions
                    .nvEncMapInputResource
                    .expect("validated NVENC function"))(self.handle, &mut map)
            },
            "map P010 texture",
        )?;
        self.mapped = map.mappedResource;
        if self.mapped.is_null() {
            self.quarantined = true;
            return Err("NVENC returned a null mapped resource; session quarantined".into());
        }
        if map.mappedBufferFmt != NV_ENC_BUFFER_FORMAT::YUV420_10BIT {
            return Err("NVENC returned an invalid mapped P010 format".into());
        }
        Ok(())
    }

    pub(super) fn read_bitstream(&mut self) -> Result<Packet> {
        let mut lock: NV_ENC_LOCK_BITSTREAM = unsafe { std::mem::zeroed() };
        lock.version = self.version.lock_bitstream_ver();
        lock.outputBitstream = self.bitstream;
        check(
            unsafe {
                (self
                    .api
                    .functions
                    .nvEncLockBitstream
                    .expect("validated NVENC function"))(self.handle, &mut lock)
            },
            "lock encoded bitstream",
        )?;
        self.locked = true;
        if lock.bitstreamBufferPtr.is_null() || lock.bitstreamSizeInBytes == 0 {
            return Err("NVENC returned an empty bitstream".into());
        }
        let data = unsafe {
            std::slice::from_raw_parts(
                lock.bitstreamBufferPtr.cast::<u8>(),
                lock.bitstreamSizeInBytes as usize,
            )
        }
        .to_vec();
        let packet = Packet {
            data,
            pts_100ns: lock.outputTimeStamp,
            keyframe: lock.pictureType == NV_ENC_PIC_TYPE::IDR,
        };
        check(
            unsafe {
                (self
                    .api
                    .functions
                    .nvEncUnlockBitstream
                    .expect("validated NVENC function"))(self.handle, self.bitstream)
            },
            "unlock bitstream",
        )?;
        self.locked = false;
        Ok(packet)
    }

    pub(super) fn release_input(&mut self) -> Result<()> {
        if !self.mapped.is_null() {
            check(
                unsafe {
                    (self
                        .api
                        .functions
                        .nvEncUnmapInputResource
                        .expect("validated NVENC function"))(
                        self.handle, self.mapped
                    )
                },
                "unmap texture",
            )?;
            self.mapped = ptr::null_mut();
        }
        Ok(())
    }

    pub(super) fn unregister(&mut self) -> Result<()> {
        if !self.registered.is_null() {
            check(
                unsafe {
                    (self
                        .api
                        .functions
                        .nvEncUnregisterResource
                        .expect("validated NVENC function"))(
                        self.handle, self.registered
                    )
                },
                "unregister texture",
            )?;
            self.registered = ptr::null_mut();
        }
        self.texture = None;
        Ok(())
    }
}
