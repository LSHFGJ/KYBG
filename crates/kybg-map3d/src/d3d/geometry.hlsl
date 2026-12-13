cbuffer Draw : register(b0) {
    column_major float4x4 projection;
    float4 rotation[3];
    float4 translation;
    float4 material;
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
};

Vertex meshVS(uint id : SV_VertexID) {
    uint4 q = packedPosition[id];
    // XYZ is millimetres within a 64 m page. Pinned vertices have zero offsets.
    float3 p = pages[q.w].xyz + float3(q.xyz) / 1000.0;
    Vertex v;
    v.view = rotate(p + translation.xyz);
    v.clip = mul(projection, float4(v.view, 1));
    v.normal = rotate(oct16(packedNormal[id]));
    return v;
}

struct Surface {
    float4 normal : SV_Target0;
    float4 albedo : SV_Target1;
};

Surface meshPS(Vertex v) {
    float3 face = cross(ddx(v.view), ddy(v.view));
    float3 n = material.w > 0.5 ? face : v.normal;
    n *= rsqrt(max(1e-20, dot(n, n)));
    float3 eye = projection[3][3] == 1.0 ? float3(0, 0, 1) : -v.view;
    if (dot(n, eye) < 0.0) n = -n;
    Surface s;
    s.normal = float4(0.5 + 0.5 * n, 1);
    s.albedo = float4(material.rgb, 1);
    return s;
}

float4 lineVS(uint id : SV_VertexID) : SV_Position {
    float3 pos = rotate(trail[id].xyz + translation.xyz);
    return mul(projection, float4(pos, 1));
}

struct Dot {
    float4 clip : SV_Position;
    float2 uv : TEXCOORD0;
};

Dot markerVS(uint id : SV_VertexID) {
    Dot d;
    d.clip = lineVS((id / 3) * 2 + 1);
    uint k = id % 3;
    d.uv = float2(k == 1 ? 3 : -1, k == 2 ? 3 : -1);
    d.clip.xy += d.uv * material.xy * d.clip.w;
    return d;
}

float4 markerPS(Dot d) : SV_Target {
    float r = dot(d.uv, d.uv);
    clip(1 - r);
    return r > 0.55 ? float4(0.08, 0.12, 0.15, 1) : float4(1, 0.78, 0.18, 1);
}

float4 linePS() : SV_Target {
    return float4(1, 0.57, 0.08, 1);
}
