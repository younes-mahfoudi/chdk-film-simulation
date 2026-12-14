/*
 * film_core.h - simulation de pellicule sur le RAW 10 bits (CHDK, IXUS 750)
 *
 * Code pur (aucun appel systeme) : compile a l'identique dans le module CHDK et
 * dans le programme de test sur PC. Les calculs sont entiers et reproduisent
 * exactement filmlab/rawprofile.py (process_quads).
 *
 * Par carre 2x2 R G1 / G2 B :
 *   noir retire -> vignettage -> shaper (racine) -> table 3D tetraedrique
 *   -> grain -> reecriture (G1/G2 gardent leur ecart = detail).
 *
 * Profils : fichiers FRW1 generes par filmlab/tools/make_film_profiles.py
 * (donnees spektrafilm, CC BY-SA 4.0).
 */
#ifndef FILM_CORE_H
#define FILM_CORE_H

#define FILM_GRAIN_BINS 256
#define FILM_HEADER     40

typedef struct {
    const char           *name;
    int                   n;
    const unsigned short *shaper;   /* 1024 : coordonnee Q8 */
    const unsigned short *lut;      /* n^3 x 3 : sortie x16 */
    const unsigned short *grain;    /* 3 x 256 : amplitude du grain */
} film_profile;

static int film_profile_size(int n)
{
    return FILM_HEADER + 1024 * 2 + n * n * n * 3 * 2 + 3 * FILM_GRAIN_BINS * 2;
}

/* Lit l'en-tete (8 premiers octets). Retourne n, ou 0 si ce n'est pas un profil. */
static int film_header_n(const unsigned char *b)
{
    int ver, n;
    if (b[0] != 'F' || b[1] != 'R' || b[2] != 'W' || b[3] != '1') return 0;
    ver = b[4] | (b[5] << 8);
    n   = b[6] | (b[7] << 8);
    if (ver != 1 || n < 2 || n > 33) return 0;
    return n;
}

/* buf : fichier complet en memoire (aligne sur 2 octets). 1 = ok. */
static int film_parse(unsigned char *buf, int len, film_profile *p)
{
    int n;
    if (len < FILM_HEADER) return 0;
    n = film_header_n(buf);
    if (!n || len < film_profile_size(n)) return 0;
    buf[FILM_HEADER - 1] = 0;
    p->name   = (const char *)buf + 8;
    p->n      = n;
    p->shaper = (const unsigned short *)(buf + FILM_HEADER);
    p->lut    = p->shaper + 1024;
    p->grain  = p->lut + n * n * n * 3;
    return 1;
}

static inline unsigned film_xs32(unsigned s)
{
    s ^= s << 13;
    s ^= s >> 17;
    s ^= s << 5;
    return s;
}

/* gain Q12 du vignettage pour la position i sur n ; k = force (Q12) */
static int film_vig_gain(int i, int n, int k)
{
    int d;
    if (n < 2) return 4096;
    d = ((2 * i - (n - 1)) * 4096) / (n - 1);
    return 4096 - ((k * ((d * d) >> 12)) >> 12);
}

static const int film_vig_k[4] = { 0, 1200, 2000, 2800 };

/* coordonnee Q8 -> indice de case et fraction 0..256 */
#define FILM_SPLIT(c, i, f)              \
    do {                                 \
        i = (c) >> 8; f = (c) & 255;     \
        if (i >= n - 1) { i = n - 2; f = 256; } \
    } while (0)

static inline void film_tetra(const film_profile *p, int cr, int cg, int cb, int *o)
{
    const int n = p->n;
    const int sr = n * n * 3, sg = n * 3, sb = 3;
    int ir, fr, ig, fg, ib, fb, a1, a2, f1, f2, f3, c;
    const unsigned short *b0, *b1, *b2, *b3;

    FILM_SPLIT(cr, ir, fr);
    FILM_SPLIT(cg, ig, fg);
    FILM_SPLIT(cb, ib, fb);

    if (fr >= fg && fg >= fb)      { a1 = sr; a2 = sr + sg; f1 = fr; f2 = fg; f3 = fb; }
    else if (fr >= fb && fb > fg)  { a1 = sr; a2 = sr + sb; f1 = fr; f2 = fb; f3 = fg; }
    else if (fb > fr && fr >= fg)  { a1 = sb; a2 = sb + sr; f1 = fb; f2 = fr; f3 = fg; }
    else if (fg > fr && fr >= fb)  { a1 = sg; a2 = sg + sr; f1 = fg; f2 = fr; f3 = fb; }
    else if (fg >= fb && fb > fr)  { a1 = sg; a2 = sg + sb; f1 = fg; f2 = fb; f3 = fr; }
    else                           { a1 = sb; a2 = sb + sg; f1 = fb; f2 = fg; f3 = fr; }

    b0 = p->lut + ir * sr + ig * sg + ib * sb;
    b1 = b0 + a1;
    b2 = b0 + a2;
    b3 = b0 + sr + sg + sb;
    for (c = 0; c < 3; c++) {
        int p0 = b0[c], p1 = b1[c], p2 = b2[c], p3 = b3[c];
        o[c] = (p0 * 256 + (p1 - p0) * f1 + (p2 - p1) * f2 + (p3 - p2) * f3) >> 8;
    }
}

/* 8 pixels 10 bits <-> 10 octets (format Canon, cf. get_raw_pixel de CHDK) */
static inline void film_unpack8(const unsigned char *a, int *p)
{
    p[0] = (a[1] << 2) | (a[0] >> 6);
    p[1] = ((a[0] & 0x3f) << 4) | (a[3] >> 4);
    p[2] = ((a[3] & 0x0f) << 6) | (a[2] >> 2);
    p[3] = ((a[2] & 0x03) << 8) | a[5];
    p[4] = (a[4] << 2) | (a[7] >> 6);
    p[5] = ((a[7] & 0x3f) << 4) | (a[6] >> 4);
    p[6] = ((a[6] & 0x0f) << 6) | (a[9] >> 2);
    p[7] = ((a[9] & 0x03) << 8) | a[8];
}

static inline void film_pack8(unsigned char *a, const int *p)
{
    a[1] = p[0] >> 2;
    a[0] = ((p[0] & 3) << 6) | (p[1] >> 4);
    a[3] = ((p[1] & 0xf) << 4) | (p[2] >> 6);
    a[2] = ((p[2] & 0x3f) << 2) | (p[3] >> 8);
    a[5] = p[3] & 0xff;
    a[4] = p[4] >> 2;
    a[7] = ((p[4] & 3) << 6) | (p[5] >> 4);
    a[6] = ((p[5] & 0xf) << 4) | (p[6] >> 6);
    a[9] = ((p[6] & 0x3f) << 2) | (p[7] >> 8);
    a[8] = p[7] & 0xff;
}

static inline int film_clip(int v, int lo, int hi)
{
    return v < lo ? lo : (v > hi ? hi : v);
}

/*
 * raw     : image RAW 10 bits empaquetee (modifiee sur place)
 * rowlen  : octets par ligne ; rows, rowpix : dimensions en pixels (pairs, rowpix % 8 == 0)
 * grain   : 0 aucun, 1 leger, 2 normal, 3 fort ; vignette : 0..3
 * vcol    : tableau de rowpix/2 entiers (gains de colonne), requis si vignette > 0
 */
static void film_process(unsigned char *raw, int rowlen, int rows, int rowpix, int black,
                         const film_profile *p, int grain, int vignette, unsigned seed, int *vcol)
{
    const int w = rowpix / 2, h = rows / 2, vmax = 1023 - black;
    const int k = film_vig_k[vignette & 3];
    int qy, qx, j, c;

    if (vignette)
        for (qx = 0; qx < w; qx++) vcol[qx] = film_vig_gain(qx, w, k);

    for (qy = 0; qy < h; qy++) {
        unsigned char *s0 = raw + (2 * qy) * rowlen;
        unsigned char *s1 = s0 + rowlen;
        unsigned st = (seed ^ (unsigned)(qy * 0x9E3779B9u)) | 1u;
        int vr = vignette ? film_vig_gain(qy, h, k) : 4096;

        for (qx = 0; qx < w; qx += 4, s0 += 10, s1 += 10) {
            int a[8], b[8];
            film_unpack8(s0, a);
            film_unpack8(s1, b);
            for (j = 0; j < 4; j++) {
                int R = a[2 * j], G1 = a[2 * j + 1], G2 = b[2 * j], B = b[2 * j + 1];
                int r = film_clip(R - black, 0, vmax);
                int g1 = film_clip(G1 - black, 0, vmax);
                int g2 = film_clip(G2 - black, 0, vmax);
                int bl = film_clip(B - black, 0, vmax);
                int g = (g1 + g2) >> 1;
                int o[3], det, o0, o1, o2;

                if (vignette) {
                    int gain = (vr * vcol[qx + j]) >> 12;
                    r = (r * gain) >> 12;
                    g = (g * gain) >> 12;
                    bl = (bl * gain) >> 12;
                }
                film_tetra(p, p->shaper[r], p->shaper[g], p->shaper[bl], o);

                if (grain) {
                    int nz[4], m;
                    for (m = 0; m < 4; m++) {
                        int u, v;
                        st = film_xs32(st); u = (int)(st >> 17);
                        st = film_xs32(st); v = (int)(st >> 17);
                        nz[m] = u + v - 32767;
                    }
                    for (c = 0; c < 3; c++) {
                        int nc = (9 * nz[0] + 14 * nz[1 + c]) >> 4;
                        int idx = film_clip(o[c] >> 6, 0, FILM_GRAIN_BINS - 1);
                        int d = (nc * (int)p->grain[c * FILM_GRAIN_BINS + idx]) >> 16;
                        if (grain == 1) d >>= 1;
                        else if (grain == 3) d *= 2;
                        o[c] += d;
                    }
                }

                o0 = (o[0] + 8) >> 4;
                o1 = (o[1] + 8) >> 4;
                o2 = (o[2] + 8) >> 4;
                det = (G1 - G2) >> 1;
                if (R  > black) a[2 * j]     = film_clip(o0 + black, 0, 1023);
                if (G1 > black) a[2 * j + 1] = film_clip(o1 + det + black, 0, 1023);
                if (G2 > black) b[2 * j]     = film_clip(o1 - det + black, 0, 1023);
                if (B  > black) b[2 * j + 1] = film_clip(o2 + black, 0, 1023);
            }
            film_pack8(s0, a);
            film_pack8(s1, b);
        }
    }
}

#endif
