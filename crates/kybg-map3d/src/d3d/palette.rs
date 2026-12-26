use crate::state::theme_id;

pub const ROLE_COUNT: usize = 12;
pub const THEME_COUNT: usize = 6;

#[derive(Clone, Copy)]
pub struct Biome {
    pub low: [f32; 3],
    pub high: [f32; 3],
    pub slope: [f32; 3],
    pub has_sea: f32,
    pub sky_top: [f32; 3],
    pub sky_horizon: [f32; 3],
    pub roles: [[f32; 3]; ROLE_COUNT],
}

const WALL: [f32; 3] = [0.50, 0.46, 0.40];
const SLAB: [f32; 3] = [0.36, 0.27, 0.18];
const STAIR: [f32; 3] = [0.48, 0.32, 0.14];
const BALCONY: [f32; 3] = [0.42, 0.40, 0.37];
const YARD: [f32; 3] = [0.23, 0.24, 0.22];
const ROCK: [f32; 3] = [0.20, 0.22, 0.24];
const DECK: [f32; 3] = [0.28, 0.23, 0.18];
const WATER: [f32; 3] = [0.038, 0.165, 0.235];
const INFERRED: [f32; 3] = [0.30, 0.31, 0.29];
const OFFICIAL_MAP: [f32; 3] = [0.21, 0.24, 0.21];

const fn roles(roof: [f32; 3], wall: [f32; 3], rock: [f32; 3]) -> [[f32; 3]; ROLE_COUNT] {
    [
        [0.14, 0.20, 0.09],
        wall,
        SLAB,
        roof,
        STAIR,
        BALCONY,
        YARD,
        rock,
        DECK,
        WATER,
        INFERRED,
        OFFICIAL_MAP,
    ]
}

const BIOMES: [Biome; THEME_COUNT] = [
    // 0: Temperate (Erangel / Taego)
    Biome {
        low: [0.13, 0.20, 0.09],
        high: [0.24, 0.27, 0.14],
        slope: [0.21, 0.21, 0.20],
        has_sea: 1.0,
        sky_top: [0.015, 0.023, 0.038],
        sky_horizon: [0.058, 0.078, 0.108],
        roles: roles([0.40, 0.18, 0.12], WALL, ROCK),
    },
    // 1: Desert (Miramar / Karakin)
    Biome {
        low: [0.34, 0.26, 0.16],
        high: [0.45, 0.34, 0.21],
        slope: [0.29, 0.20, 0.13],
        has_sea: 1.0,
        sky_top: [0.024, 0.028, 0.042],
        sky_horizon: [0.088, 0.082, 0.072],
        roles: roles([0.44, 0.21, 0.13], [0.54, 0.47, 0.38], [0.27, 0.20, 0.15]),
    },
    // 2: Jungle (Sanhok)
    Biome {
        low: [0.09, 0.17, 0.08],
        high: [0.17, 0.25, 0.11],
        slope: [0.17, 0.18, 0.16],
        has_sea: 1.0,
        sky_top: [0.014, 0.024, 0.032],
        sky_horizon: [0.052, 0.076, 0.086],
        roles: roles([0.36, 0.21, 0.15], [0.46, 0.43, 0.36], [0.18, 0.20, 0.19]),
    },
    // 3: Snow (Vikendi)
    Biome {
        low: [0.32, 0.36, 0.39],
        high: [0.58, 0.62, 0.66],
        slope: [0.21, 0.23, 0.27],
        has_sea: 1.0,
        sky_top: [0.018, 0.026, 0.044],
        sky_horizon: [0.076, 0.092, 0.122],
        roles: roles([0.20, 0.25, 0.33], [0.48, 0.48, 0.50], [0.22, 0.24, 0.27]),
    },
    // 4: Volcanic (Paramo)
    Biome {
        low: [0.11, 0.10, 0.10],
        high: [0.22, 0.19, 0.16],
        slope: [0.14, 0.13, 0.14],
        has_sea: 0.0,
        sky_top: [0.018, 0.020, 0.030],
        sky_horizon: [0.068, 0.066, 0.074],
        roles: roles([0.24, 0.20, 0.21], [0.44, 0.41, 0.37], [0.15, 0.15, 0.16]),
    },
    // 5: Urban (Haven / Deston / Rondo)
    Biome {
        low: [0.16, 0.18, 0.16],
        high: [0.25, 0.26, 0.22],
        slope: [0.19, 0.20, 0.22],
        has_sea: 1.0,
        sky_top: [0.015, 0.022, 0.038],
        sky_horizon: [0.060, 0.076, 0.105],
        roles: roles([0.18, 0.26, 0.36], [0.47, 0.46, 0.44], ROCK),
    },
];

pub fn biome(theme: usize) -> &'static Biome {
    &BIOMES[theme.min(THEME_COUNT - 1)]
}

pub fn biome_for_effects(effects: u32) -> &'static Biome {
    biome(theme_id(effects))
}
