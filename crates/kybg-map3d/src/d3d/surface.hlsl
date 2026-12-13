cbuffer Camera : register(b0) {
    column_major float4x4 projection;
    column_major float4x4 inverseProjection;
    float2 size;
    float creaseStrength;
    float aoStrength;
    float4 skyTop;
    float4 skyHorizon;
};

Texture2D<float> depthTex : register(t0);
Texture2D<float4> normals : register(t1);
Texture2D<float4> albedo : register(t2);
Texture2D<float4> visibilityTex : register(t3);

float4 screenVS(uint id : SV_VertexID) : SV_Position {
    float2 p = float2((id << 1) & 2, id & 2);
    return float4(p * 2.0 - 1.0, 0, 1);
}

bool inside(int2 p) {
    return all(p >= 0) && all(p < int2(size));
}

float3 normalAt(int2 p) {
    return normalize(normals[p].xyz * 2.0 - 1.0);
}

float3 reconstruct(int2 p) {
    float2 uv = (float2(p) + 0.5) / size;
    float2 ndc = uv * float2(2, -2) + float2(-1, 1);
    float4 v = mul(inverseProjection, float4(ndc, depthTex[p], 1));
    return v.xyz / v.w;
}

float metresPerPixel(float3 v) {
    float w = abs(mul(projection, float4(v, 1)).w);
    return max(1e-5, 2.0 * w / max(1e-5, size.y * abs(projection[1][1])));
}

int2 offsetOf(int k) {
    return int2(k & 1, k >> 1);
}

float occlusion(int2 p) {
    const float radius = 1.2;
    const float bias = 0.025;
    const int taps = 12;
    float3 n = normalAt(p);
    float3 v = reconstruct(p);
    float pixels = min(64.0, radius / metresPerPixel(v));
    if (pixels < 1.0) return 0.0;
    float seed = frac(52.982 * frac(dot(float2(p), float2(0.06711, 0.00584))));
    float sum = 0;
    [loop] for (int i = 0; i < taps; i++) {
        float angle = 2.39996323 * i + 6.2831853 * seed;
        float stepPx = max(1.0, pixels * (i + 0.5) / taps);
        int2 q = p + int2(round(stepPx * float2(cos(angle), sin(angle))));
        if (!inside(q) || depthTex[q] >= 1) continue;
        float3 delta = reconstruct(q) - v;
        float dist = max(length(delta), 1e-4);
        float horizon = max(0.0, (dot(n, delta) - bias) / dist);
        sum += horizon * (1.0 - smoothstep(0, radius, dist));
    }
    return min(0.8, sum * aoStrength / taps);
}

// Store the nearest guide's offset to handle thin surfaces and odd viewport edges.
float4 aoPS(float4 pos : SV_Position) : SV_Target {
    int2 base = int2(pos.xy) * 2;
    int2 best = base;
    float nearest = 1;
    [unroll] for (int i = 0; i < 4; i++) {
        int2 q = base + offsetOf(i);
        if (inside(q) && depthTex[q] < nearest) {
            nearest = depthTex[q];
            best = q;
        }
    }
    if (nearest >= 1) return float4(1, 0, 0, 0);
    return float4(1.0 - occlusion(best), float2(best - base), 1);
}

struct Guide {
    float3 position;
    float3 normal;
    float pixel;
};

float bilateral(int2 p, Guide g) {
    float2 uv = (float2(p) + 0.5) * 0.5 - 0.5;
    float weight = 0;
    float sum = 0;
    [unroll] for (int k = 0; k < 4; k++) {
        int2 q = int2(floor(uv)) + offsetOf(k);
        if (!inside(q * 2)) continue;
        float4 tap = visibilityTex[q];
        if (tap.a < 0.5) continue;
        int2 guide = q * 2 + int2(round(tap.gb));
        float3 delta = reconstruct(guide) - g.position;
        float distance = abs(dot(delta, g.normal)) / max(0.015, 0.35 * g.pixel);
        float angle = saturate(dot(g.normal, normalAt(guide)));
        float2 tent = saturate(1.0 - abs(float2(q) - uv));
        float w = tent.x * tent.y * exp2(-distance) * pow(angle, 8.0);
        sum += w * tap.r;
        weight += w;
    }
    return weight < 1e-5 ? 1.0 : sum / weight;
}

float crease(int2 p, Guide g) {
    const int2 offsets[4] = { int2(-1,0), int2(1,0), int2(0,-1), int2(0,1) };
    float edge = 0;
    [unroll] for (int i = 0; i < 4; i++) {
        int2 q = p + offsets[i];
        if (!inside(q)) continue;
        if (depthTex[q] >= 1.0) return 1.0;
        float3 delta = reconstruct(q) - g.position;
        float height = abs(dot(delta, g.normal)) / max(0.02, g.pixel);
        float bend = 1.0 - dot(g.normal, normalAt(q));
        edge = max(edge, max(smoothstep(0.08, 0.32, bend), smoothstep(0.3, 1.2, height)));
    }
    return edge;
}

float4 shadePS(float4 pos : SV_Position) : SV_Target {
    int2 p = int2(pos.xy);
    if (depthTex[p] >= 1.0) {
        float v = saturate(pos.y / max(1.0, size.y));
        float3 sky = lerp(skyTop.rgb, skyHorizon.rgb, pow(v, 0.75));
        return float4(max(0.0, 1.055 * pow(max(saturate(sky), 1e-6), 1.0 / 2.4) - 0.055), 1);
    }
    Guide g;
    g.position = reconstruct(p);
    g.normal = normalAt(p);
    g.pixel = metresPerPixel(g.position);
    float ao = aoStrength > 0 ? bilateral(p, g) : 1;
    float edge = creaseStrength > 0 ? crease(p, g) * creaseStrength : 0;
    float3 light = normalize(float3(-0.38, 0.57, 0.73));
    float direct = 0.44 * saturate(dot(g.normal, light));
    float hemi = 0.5 + 0.5 * g.normal.y;
    float3 ambient = lerp(float3(0.42, 0.44, 0.48), float3(0.58, 0.64, 0.74), hemi) * ao;
    float3 sun = float3(1.04, 0.98, 0.89) * direct;
    float3 rgb = albedo[p].rgb * (ambient + sun);
    rgb = lerp(rgb, float3(0.035, 0.050, 0.068), edge);
    float fog = smoothstep(750.0, 2600.0, length(g.position)) * 0.72;
    rgb = lerp(rgb, skyHorizon.rgb, fog);
    return float4(max(0.0, 1.055 * pow(max(saturate(rgb), 1e-6), 1.0 / 2.4) - 0.055), 1);
}
