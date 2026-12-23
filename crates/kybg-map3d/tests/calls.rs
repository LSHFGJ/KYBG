use kybg_map3d::*;
use std::{ffi::CString, fs, path::PathBuf, ptr, slice};

// A zlib KTL1 triangle at x = 2, role 1, floor -1, span "wall".
const WALL: &[u8] = &[
    75, 84, 76, 49, 1, 0, 1, 0, 114, 0, 0, 0, 48, 0, 0, 0, 246, 22, 192, 101, 0, 0, 0, 0, 120, 156,
    99, 96, 64, 0, 70, 32, 102, 134, 210, 48, 140, 14, 46, 176, 195, 232, 5, 252, 48, 62, 136, 245,
    191, 1, 4, 17, 230, 128, 240, 255, 255, 140, 40, 102, 178, 48, 148, 39, 230, 228, 0, 0, 188,
    142, 12, 34,
];

fn ray() -> KybgJob {
    KybgJob {
        start: [0., 0., 1.],
        finish: [4., 0., 1.],
        roles: KYBG_SOLIDS,
        floor: KYBG_FLOOR_ANY,
        ..Default::default()
    }
}

#[test]
fn cast_batch_and_borrow_span() {
    let mut handle = ptr::null_mut();
    let mut jobs = [ray(); 3];
    jobs[1].roles = 0;
    jobs[2].finish = jobs[2].start;
    let mut text = ptr::null();
    unsafe {
        assert_eq!(
            KYBG_OK,
            kybg_map3d_v1_open(WALL.as_ptr(), WALL.len(), &mut handle)
        );
        assert_eq!(KYBG_OK, kybg_map3d_v1_cast(handle, jobs.as_mut_ptr(), 3));
        assert_eq!([1, 0, -1], jobs.map(|j| j.state));
        let hit = jobs[0];
        assert_eq!(
            (2., 0, 1, -1),
            (hit.metres, hit.triangle, hit.hit_role, hit.hit_floor)
        );
        let len = kybg_map3d_v1_name(handle, hit.span, &mut text);
        assert_eq!(b"wall", slice::from_raw_parts(text, len));
        assert_eq!(0, kybg_map3d_v1_name(handle, 1, &mut text));
        assert!(text.is_null());
        kybg_map3d_v1_close(handle);
    }
}

#[test]
fn invalid_arguments_and_corrupt_packets() {
    let mut tile = ptr::dangling_mut();
    unsafe {
        assert_eq!(KYBG_INVALID, kybg_map3d_v1_open(ptr::null(), 24, &mut tile));
        assert!(tile.is_null());
        assert_eq!(
            KYBG_FORMAT,
            kybg_map3d_v1_open(WALL.as_ptr(), 24, &mut tile)
        );
        assert!(tile.is_null());
        assert_eq!(KYBG_INVALID, kybg_map3d_v1_cast(tile, ptr::null_mut(), 0));
        assert_eq!(
            KYBG_INVALID,
            kybg_map3d_v1_world_open(ptr::null(), ptr::null_mut())
        );
        assert_eq!(KYBG_INVALID, kybg_view_v1_resize(ptr::null_mut(), 1, 1));
        assert_eq!(
            KYBG_INVALID,
            kybg_view_v1_set_overlay(ptr::null_mut(), ptr::null())
        );
        assert_eq!(
            KYBG_INVALID,
            kybg_view_v1_shared(ptr::null_mut(), ptr::null_mut())
        );
        kybg_map3d_v1_close(tile);
        kybg_map3d_v1_world_close(ptr::null_mut());
        kybg_view_v1_destroy(ptr::null_mut());
    }
}

#[test]
fn clear_tracks_rejects_null_handle() {
    assert_eq!(KYBG_INVALID, unsafe {
        kybg_view_v1_clear_tracks(ptr::null_mut())
    });
}

struct Map(PathBuf);

impl Map {
    fn create() -> Self {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join(format!(".abi-test-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let fixture = Self(root);
        fs::create_dir_all(fixture.0.join("packed/demo")).unwrap();
        fs::write(fixture.0.join("packed/demo/0_0.ktile"), WALL).unwrap();
        let atlas =
            r#"{"tiles":[{"name":"demo/0_0.ktile","origin":[0,0,0],"bounds":[2,0,0,2,4,4]}]}"#;
        fs::write(fixture.0.join("packing.json"), atlas).unwrap();
        fixture
    }

    fn open(&self, budget: usize) -> *mut KybgWorld {
        let root = CString::new(self.0.to_str().unwrap()).unwrap();
        let cfg = KybgConfig {
            root: root.as_ptr(),
            map: c"demo".as_ptr(),
            variant: c"packed".as_ptr(),
            budget,
        };
        let mut world = ptr::null_mut();
        assert_eq!(KYBG_OK, unsafe {
            kybg_map3d_v1_world_open(&cfg, &mut world)
        });
        world
    }
}

impl Drop for Map {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}

#[test]
fn world_uses_pointer_focus_and_disambiguates_missing_jobs() {
    let fixture = Map::create();
    let w = fixture.open(1 << 20);
    let mut job = KybgWorldJob {
        ray: ray(),
        x: -1,
        z: -1,
    };
    let focus = KybgFocus {
        width: 3,
        ..Default::default()
    };
    let mut window = KybgWindow::default();
    unsafe {
        assert_eq!(
            KYBG_INVALID,
            kybg_map3d_v1_neighborhood(w, ptr::null(), &mut window)
        );
        assert_eq!(KYBG_OK, kybg_map3d_v1_neighborhood(w, &focus, &mut window));
        assert_eq!((1, 1), (window.candidates, window.resident));
        assert_eq!(KYBG_OK, kybg_map3d_v1_query_ray_world(w, &mut job, 1));
        assert_eq!((1, 0, 0), (job.ray.state, job.x, job.z));
        assert_eq!(KYBG_OK, kybg_map3d_v1_evict(w, 0, 0));
        assert_eq!(KYBG_OK, kybg_map3d_v1_query_ray_world(w, &mut job, 1));
        assert_eq!((KYBG_MISSING, 0, 0), (job.ray.state, job.x, job.z));
    }
    check_stats(w);
    let small = fixture.open(1);
    unsafe {
        assert_eq!(KYBG_BUDGET, kybg_map3d_v1_load_tile(small, 0, 0));
        kybg_map3d_v1_world_close(small);
    }
}

fn check_stats(w: *mut KybgWorld) {
    let mut stats = KybgStats::default();
    unsafe {
        assert_eq!(KYBG_OK, kybg_map3d_v1_load_tile(w, 0, 0));
        assert_eq!(KYBG_OK, kybg_map3d_v1_world_clear(w));
        assert_eq!(KYBG_OK, kybg_map3d_v1_world_stats(w, &mut stats));
        assert_eq!(
            (2, 2, 2, 0),
            (stats.queries, stats.loads, stats.evictions, stats.bytes)
        );
        kybg_map3d_v1_world_close(w);
    }
}

#[cfg(not(windows))]
#[test]
fn native_creation_allows_zero_hwnd() {
    let mut out = ptr::dangling_mut();
    let desc = KybgViewDesc {
        bytes: size_of::<KybgViewDesc>() as u32,
        abi: 1,
        child_hwnd: 0,
        ..Default::default()
    };
    unsafe {
        assert_eq!(KYBG_UNSUPPORTED, kybg_view_v1_create(&desc, &mut out));
        assert!(out.is_null());
    }
}

#[cfg(not(windows))]
#[test]
fn native_creation_is_unsupported_after_validation() {
    let mut out = ptr::dangling_mut();
    let mut desc = KybgViewDesc {
        abi: 1,
        child_hwnd: 1,
        ..Default::default()
    };
    unsafe {
        assert_eq!(KYBG_INVALID, kybg_view_v1_create(&desc, &mut out));
        assert!(out.is_null());
        desc.bytes = size_of::<KybgViewDesc>() as u32;
        assert_eq!(KYBG_UNSUPPORTED, kybg_view_v1_create(&desc, &mut out));
        assert!(out.is_null());
    }
}
