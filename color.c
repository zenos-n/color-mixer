#include <math.h>
#include <stddef.h>

static float clamp(float x, float lo, float hi) { return fminf(hi, fmaxf(lo, x)); }
static float linear(float x) { return x <= .04045f ? x / 12.92f : powf((x + .055f) / 1.055f, 2.4f); }
static float encode(float x) { return x <= .0031308f ? x * 12.92f : 1.055f * powf(x, 1.f / 2.4f) - .055f; }
static float pq(float nits) {
    float x = powf(nits / 10000.f, 2610.f / 16384.f);
    return powf((3424.f / 4096.f + 2413.f / 128.f * x) / (1.f + 2392.f / 128.f * x), 2523.f / 32.f);
}

/* Rotate chroma while preserving Rec.709 linear luminance and neutral grays. */
static void hue(float *r, float *g, float *b, float cosine, float sine) {
    float y=.2126f * *r + .7152f * *g + .0722f * *b;
    float u=(*b-y)/1.8556f,v=(*r-y)/1.5748f;
    float rotated_u=u*cosine-v*sine,rotated_v=u*sine+v*cosine;
    *r=y+1.5748f*rotated_v;*b=y+1.8556f*rotated_u;
    *g=(y-.2126f * *r-.0722f * *b)/.7152f;
}

/* Parameters: exposure, contrast, gamma, saturation, shadows, R/G/B gain, white nits, hue degrees. */
void grade(const unsigned char *src, int width, int height, int stride, int channels,
           float *dst, const float *p, int hdr) {
    float lut[3][256], transfer[16385];
    float cosine=cosf(p[9]*.01745329252f),sine=sinf(p[9]*.01745329252f);
    for (int c = 0; c < 3; c++) for (int i = 0; i < 256; i++) {
        float v = i / 255.f;
        float adjusted = clamp((v - .5f) * p[1] + .5f + p[4] * (1-v) * (1-v), 0, 1);
        lut[c][i] = linear(powf(adjusted, 1.f / p[2])) * exp2f(p[0]) * p[5+c];
    }
    for (int i = 0; i <= 16384; i++)
        transfer[i] = hdr ? pq(powf(i / 16384.f, 2) * 1000.f) : encode(powf(i / 16384.f, 2));
    for (int y = 0; y < height; y++) for (int x = 0; x < width; x++) {
        const unsigned char *s = src + y * stride + x * channels;
        float r = lut[0][s[0]], g = lut[1][s[1]], b = lut[2][s[2]];
        float l = .2126f*r + .7152f*g + .0722f*b;
        r = l + (r-l)*p[3];
        g = l + (g-l)*p[3];
        b = l + (b-l)*p[3];
        if (p[9]!=0) hue(&r,&g,&b,cosine,sine);
        if (hdr) {
            /* Negative working-space channels represent valid wide-gamut colors. */
            /* Linear sRGB / D65 to linear BT.2020 / D65, then absolute PQ. */
            float rr = .627404f*r + .329283f*g + .043313f*b;
            float gg = .069097f*r + .919540f*g + .011362f*b;
            float bb = .016391f*r + .088013f*g + .895595f*b;
            r = rr; g = gg; b = bb;
        } else {
            r = clamp(r, 0, 1); g = clamp(g, 0, 1); b = clamp(b, 0, 1);
        }
        float scale = hdr ? p[8] / 1000.f : 1.f;
        float *d = dst + ((size_t)y * width + x) * 4;
        d[0] = transfer[(int)(sqrtf(clamp(r * scale, 0, 1)) * 16384.f + .5f)];
        d[1] = transfer[(int)(sqrtf(clamp(g * scale, 0, 1)) * 16384.f + .5f)];
        d[2] = transfer[(int)(sqrtf(clamp(b * scale, 0, 1)) * 16384.f + .5f)];
        d[3] = 1;
    }
}

static float adjust_hdr(float v, const float *p, int channel) {
    if (p[1] != 1 || p[2] != 1 || p[4] != 0) {
        float e = copysignf(encode(fabsf(v)), v);
        e = (e - .5f)*p[1] + .5f + p[4]*powf(1-clamp(e,0,1),2);
        e = copysignf(powf(fabsf(e), 1.f/p[2]), e);
        v = copysignf(linear(fabsf(e)), e);
    }
    return v * exp2f(p[0]) * p[5+channel];
}

/* ffmpeg zscale supplies planar G/B/R float32, linear sRGB, 203-nit nominal white. */
void grade_hdr(const float *src, int width, int height, float *dst, const float *p, int hdr) {
    size_t count=(size_t)width*height;
    float transfer[16385];
    float cosine=cosf(p[9]*.01745329252f),sine=sinf(p[9]*.01745329252f);
    for (int i=0;i<=16384;i++) {
        float v=powf(i/16384.f,2);
        transfer[i]=hdr ? pq(v*1000.f) : encode(v);
    }
    for (size_t i=0;i<count;i++) {
        float r=adjust_hdr(src[count*2+i],p,0);
        float g=adjust_hdr(src[i],p,1);
        float b=adjust_hdr(src[count+i],p,2);
        float l=.2126f*r+.7152f*g+.0722f*b;
        r=l+(r-l)*p[3];g=l+(g-l)*p[3];b=l+(b-l)*p[3];
        if (p[9]!=0) hue(&r,&g,&b,cosine,sine);
        if (hdr) {
            float rr=.627404f*r+.329283f*g+.043313f*b;
            float gg=.069097f*r+.919540f*g+.011362f*b;
            float bb=.016391f*r+.088013f*g+.895595f*b;
            r=rr;g=gg;b=bb;
        }
        float scale=hdr ? p[8]/1000.f : 1.f;
        dst[i*4]=transfer[(int)(sqrtf(clamp(r*scale,0,1))*16384.f+.5f)];
        dst[i*4+1]=transfer[(int)(sqrtf(clamp(g*scale,0,1))*16384.f+.5f)];
        dst[i*4+2]=transfer[(int)(sqrtf(clamp(b*scale,0,1))*16384.f+.5f)];
        dst[i*4+3]=1;
    }
}
