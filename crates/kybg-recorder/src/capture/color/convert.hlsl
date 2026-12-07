Texture2D<float4> source : register(t0);
cbuffer Params : register(b0) { float2 outputSize; float2 contentSize; float2 fitSize; float2 fitOrigin; };

float3 sampleWindow(float2 pixel) {
    float2 uv = (pixel - fitOrigin) / fitSize;
    if (any(uv < 0.0) || any(uv >= 1.0)) return 0.0;
    float2 p = clamp(uv * contentSize - 0.5, 0.0, contentSize - 1.0);
    int2 a = int2(floor(p));
    int2 b = min(a + 1, int2(contentSize) - 1);
    float2 f = frac(p);
    return lerp(lerp(source.Load(int3(a, 0)).rgb, source.Load(int3(b.x, a.y, 0)).rgb, f.x),
                lerp(source.Load(int3(a.x, b.y, 0)).rgb, source.Load(int3(b, 0)).rgb, f.x), f.y);
}
float3 pq(float3 nits) {
    const float m1 = 2610.0 / 16384.0, m2 = 2523.0 / 32.0;
    const float c1 = 3424.0 / 4096.0, c2 = 2413.0 / 128.0, c3 = 2392.0 / 128.0;
    float3 p = pow(saturate(nits / 10000.0), m1);
    return pow((c1 + c2 * p) / (1.0 + c3 * p), m2);
}
float3 yuv(float2 pixel) {
    float3 s = sampleWindow(pixel);
    float3 rgb = float3(dot(s, float3(0.627404, 0.329283, 0.043313)),
                        dot(s, float3(0.069097, 0.919540, 0.011362)),
                        dot(s, float3(0.016391, 0.088013, 0.895595)));
    float3 p = pq(max(rgb, 0.0) * 80.0);
    float y = dot(p, float3(0.2627, 0.6780, 0.0593));
    return float3(y, (p.b - y) / 1.8814, (p.r - y) / 1.4746);
}
float quantize(float x, float scale, float offset, float low, float high) {
    return round(clamp(x * scale + offset, low, high)) * (64.0 / 65535.0);
}
float4 vs(uint id : SV_VertexID) : SV_Position {
    float2 p = float2((id << 1) & 2, id & 2);
    return float4(p * float2(2, -2) + float2(-1, 1), 0, 1);
}
float psY(float4 pos : SV_Position) : SV_Target {
    return quantize(yuv(pos.xy).x, 876.0, 64.0, 64.0, 940.0);
}
float2 psUV(float4 pos : SV_Position) : SV_Target {
    float2 p = floor(pos.xy) * 2.0 + 0.5;
    float2 uv = (yuv(p).yz + yuv(p + float2(1, 0)).yz + yuv(p + float2(0, 1)).yz + yuv(p + 1).yz) * 0.25;
    return float2(quantize(uv.x, 896.0, 512.0, 64.0, 960.0), quantize(uv.y, 896.0, 512.0, 64.0, 960.0));
}

static const float3 luma709 = float3(0.2126, 0.7152, 0.0722);

float3 sdrYuv(float3 linearRgb) {
    float3 rgb = saturate(linearRgb);
    float3 encoded = lerp(4.5 * rgb, 1.099 * pow(rgb, 0.45) - 0.099, step(0.018, rgb));
    float y = dot(encoded, luma709);
    return float3(y, (encoded.b - y) / 1.8556, (encoded.r - y) / 1.5748);
}
float quantize8(float x, float scale, float offset, float low, float high) {
    return round(clamp(x * scale + offset, low, high)) / 255.0;
}
float psSdrY(float4 pos : SV_Position) : SV_Target {
    return quantize8(sdrYuv(sampleWindow(pos.xy)).x, 219.0, 16.0, 16.0, 235.0);
}
float2 psSdrUV(float4 pos : SV_Position) : SV_Target {
    float2 p = floor(pos.xy) * 2.0 + 0.5;
    float2 uv = (sdrYuv(sampleWindow(p)).yz + sdrYuv(sampleWindow(p + float2(1, 0))).yz
               + sdrYuv(sampleWindow(p + float2(0, 1))).yz + sdrYuv(sampleWindow(p + 1)).yz) * 0.25;
    return float2(quantize8(uv.x, 224.0, 128.0, 16.0, 240.0), quantize8(uv.y, 224.0, 128.0, 16.0, 240.0));
}

float3 toneMappedYuv(float2 pixel) {
    const float knee = 0.55;
    const float headroom = 1.0 - knee;
    float3 rgb = sampleWindow(pixel);
    float y = dot(rgb, luma709);
    if (y <= 0.0) return 0.0;
    // Preserve shadows and roll highlights toward white. In scRGB, the
    // nominal 80-nit white (1.0) maps to 0.775 in linear SDR.
    float over = max(y - knee, 0.0);
    float mapped = min(y, knee) + over / (1.0 + over / headroom);
    float3 chroma = (rgb - y) * (mapped / y);
    // Fit wide-gamut colors to BT.709 at the same luminance and hue.
    float upper = max(chroma.r, max(chroma.g, chroma.b));
    float lower = -min(chroma.r, min(chroma.g, chroma.b));
    const float epsilon = 1e-6;
    float chromaScale = saturate(min((1.0 - mapped) / max(upper, epsilon), mapped / max(lower, epsilon)));
    return sdrYuv(mapped + chroma * chromaScale);
}
float psToneMappedY(float4 pos : SV_Position) : SV_Target {
    return quantize8(toneMappedYuv(pos.xy).x, 219.0, 16.0, 16.0, 235.0);
}
float2 psToneMappedUV(float4 pos : SV_Position) : SV_Target {
    float2 p = floor(pos.xy) * 2.0 + 0.5;
    float2 uv = (toneMappedYuv(p).yz + toneMappedYuv(p + float2(1, 0)).yz + toneMappedYuv(p + float2(0, 1)).yz + toneMappedYuv(p + 1).yz) * 0.25;
    return float2(quantize8(uv.x, 224.0, 128.0, 16.0, 240.0), quantize8(uv.y, 224.0, 128.0, 16.0, 240.0));
}
