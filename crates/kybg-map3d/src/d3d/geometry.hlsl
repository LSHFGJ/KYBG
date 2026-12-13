cbuffer Draw : register(b0) {
    column_major float4x4 projection;
    float4 rotation[3];
    float4 translation;
    float4 material;
    float4 biomeLow;
    float4 biomeHigh;
    float4 seaParams;
};

Buffer<uint4> packedPosition : register(t0);
Buffer<float4> pages : register(t1);
Buffer<uint> packedNormal : register(t2);
Buffer<float4> trail : register(t3);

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

struct Vertex {
    float4 clip : SV_Position;
    float3 view : TEXCOORD0;
    float3 normal : TEXCOORD1;
    float2 worldMeta : TEXCOORD2;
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
    v.worldMeta = float2(p.y + translation.w, worldN.y);
    return v;
}

struct Surface {
    float4 normal : SV_Target0;
    float4 albedo : SV_Target1;
};

float3 terrainColor(float worldY, float worldUp, float fw) {
    bool hasSea = biomeLow.w > 0.5;
    float relY = hasSea ? (worldY - seaParams.x) : worldY;
    float elev = smoothstep(2.0, 140.0, relY);
    float3 color = lerp(biomeLow.rgb, biomeHigh.rgb, elev);
    float cliff = smoothstep(0.18, 0.52, 1.0 - saturate(worldUp));
    color = lerp(color, material.rgb, cliff);
    if (hasSea && relY <= 0.0) {
        float depth = saturate(-relY * 0.08);
        return lerp(float3(0.052, 0.210, 0.285), float3(0.017, 0.072, 0.135), depth);
    }
    float d10 = abs(frac(worldY * 0.1 - 0.5) - 0.5) / (fw * 0.1);
    float d50 = abs(frac(worldY * 0.02 - 0.5) - 0.5) / (fw * 0.02);
    float c10 = (1.0 - smoothstep(0.0, 1.35, d10)) * saturate(1.0 - fw * 0.18);
    float c50 = (1.0 - smoothstep(0.0, 1.50, d50)) * saturate(1.0 - fw * 0.04);
    float contour = max(c10 * 0.14, c50 * 0.28);
    color = lerp(color, color * 0.52, contour);
    if (hasSea && relY < 2.0) {
        float shore = 1.0 - smoothstep(0.0, 2.0, relY);
        float3 sand = (biomeHigh.w > 2.5 && biomeHigh.w < 3.5)
            ? float3(0.32, 0.34, 0.36)
            : float3(0.36, 0.31, 0.21);
        color = lerp(color, sand, shore * 0.85);
    }
    return color;
}

Surface meshPS(Vertex v) {
    float3 face = cross(ddx(v.view), ddy(v.view));
    float fw = max(fwidth(v.worldMeta.x), 1e-4);
    uint role = (uint)(material.w + 0.5);
    bool materialFlat = (role != 0 && role != 7 && role != 9);
    float3 n = materialFlat ? face : v.normal;
    n *= rsqrt(max(1e-20, dot(n, n)));
    float3 eye = projection[3][3] == 1.0 ? float3(0, 0, 1) : -v.view;
    if (dot(n, eye) < 0.0) n = -n;
    float3 color = (role == 0) ? terrainColor(v.worldMeta.x, v.worldMeta.y, fw) : material.rgb;
    Surface s;
    s.normal = float4(0.5 + 0.5 * n, 1);
    s.albedo = float4(color, 1);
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
