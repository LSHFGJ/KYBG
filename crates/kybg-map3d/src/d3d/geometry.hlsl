cbuffer Draw : register(b0) {
    column_major float4x4 projection;
    float4 rotation[3];
    float4 translation;
    float4 material;
    float4 biomeLow;
    float4 biomeHigh;
    float4 seaParams;
    float4 basemapUV;
};

Buffer<uint4> packedPosition : register(t0);
Buffer<float4> pages : register(t1);
Buffer<uint> packedNormal : register(t2);
Buffer<float4> trail : register(t3);
Texture2D<float4> basemapTex : register(t4);
SamplerState basemapSamp : register(s0);

float3 rotate(float3 p) {
    return rotation[0].xyz * p.x + rotation[1].xyz * p.y + rotation[2].xyz * p.z;
}

float3 oct16(uint code) {
    float2 xy = float2(code & 255, code >> 8) / 127.5 - 1.0;
    float z = 1.0 - abs(xy.x) - abs(xy.y);
    if (z < 0.0) {
        float2 signXY = float2(xy.x >= 0 ? 1 : -1, xy.y >= 0 ? 1 : -1);
        xy = (1.0 - abs(xy.yx)) * signXY;
    }
    return normalize(float3(xy, z));
}

float hash12(float2 p) {
    float3 p3 = frac(float3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return frac((p3.x + p3.y) * p3.z);
}

float vnoise(float2 p) {
    float2 i = floor(p);
    float2 f = frac(p);
    float2 u = f * f * (3.0 - 2.0 * f);
    return lerp(
        lerp(hash12(i), hash12(i + float2(1, 0)), u.x),
        lerp(hash12(i + float2(0, 1)), hash12(i + float2(1, 1)), u.x),
        u.y
    );
}

float detailGrain(float2 worldXZ, float pixM, float scaleM) {
    float fade = saturate(1.0 - pixM * scaleM * 1.4);
    if (fade <= 0.001) return 0.0;
    float n0 = vnoise(worldXZ * scaleM) - 0.5;
    float n1 = vnoise(worldXZ * (scaleM * 3.1) + 17.3) - 0.5;
    return (n0 * 0.65 + n1 * 0.35) * fade;
}

struct Vertex {
    float4 clip : SV_Position;
    float3 view : TEXCOORD0;
    float3 normal : TEXCOORD1;
    float4 worldPos : TEXCOORD2;
    float2 uv : TEXCOORD3;
};

Vertex meshVS(uint id : SV_VertexID) {
    uint4 q = packedPosition[id];
    // XYZ is millimetres within a 64 m page. Pinned vertices have zero offsets.
    float3 p = pages[q.w].xyz + float3(q.xyz) / 1000.0;
    float3 worldN = oct16(packedNormal[id]);
    Vertex v;
    v.view = rotate(p + translation.xyz);
    v.clip = mul(projection, float4(v.view, 1));
    v.normal = rotate(worldN);
    v.worldPos = float4(p.x + seaParams.y, p.y + translation.w, p.z + seaParams.z, worldN.y);
    v.uv = p.xz * basemapUV.zw + basemapUV.xy;
    return v;
}

struct Surface {
    float4 normal : SV_Target0;
    float4 albedo : SV_Target1;
};

float3 terrainColor(float4 worldPos, float2 uv, float fw, float pixM) {
    float worldY = worldPos.y;
    bool hasSea = biomeLow.w > 0.5;
    float relY = hasSea ? (worldY - seaParams.x) : worldY;
    if (hasSea && relY <= 0.0) {
        float depth = saturate(-relY * 0.08);
        return lerp(float3(0.052, 0.210, 0.285), float3(0.017, 0.072, 0.135), depth);
    }
    float cliff = smoothstep(0.22, 0.55, 1.0 - saturate(worldPos.w));
    float strata = 0.88 + 0.24 * vnoise(float2((worldPos.x + worldPos.z) * 0.08, worldY * 0.55));
    float grain = detailGrain(worldPos.xz, pixM, 0.75) * 0.18 + detailGrain(worldPos.xz, pixM, 2.4) * 0.10;
    float d50 = abs(frac(worldY * 0.02 - 0.5) - 0.5) / (fw * 0.02);
    float c50 = (1.0 - smoothstep(0.0, 1.50, d50)) * saturate(1.0 - fw * 0.04);

    if (seaParams.w > 0.5) {
        float3 sat = basemapTex.Sample(basemapSamp, uv).rgb;
        float3 color = pow(max(sat, 1e-5), 0.78) * 1.28;
        color = lerp(color, material.rgb * strata, cliff * 0.65);
        color *= 1.0 + grain * (1.0 - 0.45 * cliff);
        color = lerp(color, color * 0.58, c50 * 0.14);
        return color;
    }

    float elev = smoothstep(2.0, 140.0, relY);
    float patchVar = (vnoise(worldPos.xz * 0.035) - 0.5) * 0.14;
    float3 color = lerp(biomeLow.rgb, biomeHigh.rgb, elev) * (1.0 + patchVar);
    color = lerp(color, material.rgb * strata, cliff);
    float d10 = abs(frac(worldY * 0.1 - 0.5) - 0.5) / (fw * 0.1);
    float c10 = (1.0 - smoothstep(0.0, 1.35, d10)) * saturate(1.0 - fw * 0.18);
    float contour = max(c10 * 0.14, c50 * 0.28);
    color = lerp(color, color * 0.52, contour);
    if (hasSea && relY < 2.0) {
        float shore = 1.0 - smoothstep(0.0, 2.0, relY);
        float3 sand = (biomeHigh.w > 2.5 && biomeHigh.w < 3.5)
            ? float3(0.32, 0.34, 0.36)
            : float3(0.36, 0.31, 0.21);
        color = lerp(color, sand, shore * 0.85);
    }
    return color * (1.0 + grain);
}

float3 waterNormal(float3 n, float2 worldXZ, float pixM) {
    float fade = saturate(1.0 - pixM * 0.28);
    if (fade <= 0.001) return n;
    const float eps = 0.25;
    float2 p0 = worldXZ * 0.09;
    float2 p1 = worldXZ * 0.31 + float2(11.7, 5.3);
    float c0 = vnoise(p0);
    float c1 = vnoise(p1);
    float dx = ((vnoise(p0 + float2(eps * 0.09, 0.0)) - c0) * 0.65
              + (vnoise(p1 + float2(eps * 0.31, 0.0)) - c1) * 0.35) / eps;
    float dz = ((vnoise(p0 + float2(0.0, eps * 0.09)) - c0) * 0.65
              + (vnoise(p1 + float2(0.0, eps * 0.31)) - c1) * 0.35) / eps;
    float3 pert = rotate(float3(-dx, 0.0, -dz)) * (0.45 * fade);
    return normalize(n + pert);
}

float3 waterColor(float4 worldPos, float ndv, float pixM) {
    float3 shallow = float3(0.052, 0.210, 0.285);
    float3 deep = float3(0.017, 0.072, 0.135);
    float body = vnoise(worldPos.xz * 0.018);
    float3 base = lerp(deep, shallow, saturate(0.28 + 0.58 * body));
    float wave = detailGrain(worldPos.xz, pixM, 0.16) * 0.16
               + detailGrain(worldPos.xz, pixM, 0.62) * 0.09;
    base *= 1.0 + wave;
    float fresnel = pow(max(1.0 - saturate(ndv), 1e-5), 3.6) * 0.36;
    return lerp(base, float3(0.11, 0.24, 0.32), fresnel);
}

Surface meshPS(Vertex v) {
    float fw = max(fwidth(v.worldPos.y), 1e-4);
    float pixM = max(length(fwidth(v.worldPos.xz)), 1e-4);
    uint role = (uint)(material.w + 0.5);
    bool materialFlat = (role != 0 && role != 7 && role != 9);
    float3 n = v.normal;
    if (materialFlat) {
        n = cross(ddx(v.view), ddy(v.view));
    }
    n *= rsqrt(max(1e-20, dot(n, n)));
    float3 eye = projection[3][3] == 1.0 ? float3(0, 0, 1) : -v.view;
    if (dot(n, eye) < 0.0) n = -n;
    float3 color = material.rgb;
    if (role == 0) {
        color = terrainColor(v.worldPos, v.uv, fw, pixM);
    } else if (role == 9) {
        float3 upView = normalize(rotate(float3(0.0, 1.0, 0.0)));
        if (dot(upView, eye) < 0.0) upView = -upView;
        n = waterNormal(upView, v.worldPos.xz, pixM);
        float3 viewDir = eye * rsqrt(max(1e-20, dot(eye, eye)));
        color = waterColor(v.worldPos, dot(n, viewDir), pixM);
    } else if (role <= 10) {
        float sg = detailGrain(v.worldPos.xz + v.worldPos.y * 0.73, pixM, 1.6);
        color *= 1.0 + sg * 0.08;
        if (role == 8 && seaParams.w > 0.5 && v.worldPos.w > 0.65) {
            float3 sat = pow(max(basemapTex.Sample(basemapSamp, v.uv).rgb, 1e-5), 0.78) * 1.24;
            color = lerp(color, sat, 0.70);
        }
    }
    Surface s;
    s.normal = float4(0.5 + 0.5 * n, 1);
    s.albedo = float4(color, role == 9 ? 0.5 : 1.0);
    return s;
}

struct LineVertex {
    float4 clip : SV_Position;
    float kind : TEXCOORD0;
};

LineVertex lineVS(uint id : SV_VertexID) {
    float4 pt = trail[id];
    float3 pos = rotate(pt.xyz + translation.xyz);
    LineVertex v;
    v.clip = mul(projection, float4(pos, 1));
    v.kind = pt.w;
    return v;
}

struct Dot {
    float4 clip : SV_Position;
    float2 uv : TEXCOORD0;
    float kind : TEXCOORD1;
};

Dot markerVS(uint id : SV_VertexID) {
    float4 pt = trail[(id / 3) * 2 + 1];
    float3 pos = rotate(pt.xyz + translation.xyz);
    Dot d;
    d.clip = mul(projection, float4(pos, 1));
    d.kind = pt.w;
    uint k = id % 3;
    d.uv = float2(k == 1 ? 3 : -1, k == 2 ? 3 : -1);
    float scale = (abs(d.kind - 1.0) < 0.25) ? 1.35 : 1.0;
    d.clip.xy += d.uv * (material.xy * scale) * d.clip.w;
    return d;
}

float4 markerPS(Dot d) : SV_Target {
    float r = dot(d.uv, d.uv);
    clip(1.0 - r);
    uint kind = (uint)(d.kind + 0.5);
    if (kind == 1) {
        if (r > 0.84) return float4(0.04, 0.10, 0.14, 1);
        return r > 0.48 ? float4(0.10, 0.86, 1.00, 1) : float4(0.96, 0.99, 1.00, 1);
    }
    if (kind == 2) {
        return r > 0.58 ? float4(0.05, 0.12, 0.09, 1) : float4(0.18, 0.86, 0.54, 1);
    }
    if (kind == 5) {
        return r > 0.55 ? float4(0.04, 0.12, 0.08, 1) : float4(0.16, 0.92, 0.48, 1);
    }
    if (kind == 6) {
        return r > 0.55 ? float4(0.14, 0.04, 0.05, 1) : float4(0.95, 0.18, 0.22, 1);
    }
    return r > 0.58 ? float4(0.14, 0.06, 0.06, 1) : float4(0.96, 0.34, 0.28, 1);
}

float4 linePS(LineVertex v) : SV_Target {
    uint kind = (uint)(v.kind + 0.5);
    if (kind == 1) return float4(0.15, 0.88, 1.00, 1);
    if (kind == 2) return float4(0.18, 0.84, 0.54, 1);
    if (kind == 3) return float4(0.14, 0.54, 1.00, 1);
    if (kind == 4) return float4(0.95, 0.97, 1.00, 1);
    if (kind == 5) return float4(0.16, 0.92, 0.48, 1);
    if (kind == 6) return float4(0.95, 0.18, 0.22, 1);
    return float4(0.76, 0.34, 0.30, 1);
}
