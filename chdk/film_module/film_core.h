/*
 * film_core.h - simulation de pellicule sur le RAW (CHDK, compacts Canon)
 *
 * Code pur (aucun appel systeme) : compile a l'identique dans le module CHDK et
 * dans le programme de test sur PC. Les calculs sont entiers et reproduisent
 * exactement filmlab/rawprofile.py (process_quads).
 *
 * RAW 10, 12 ou 14 bits, empaquete comme dans CHDK (get_raw_pixel / set_raw_pixel),
 * capteur RGGB, GRBG, GBRG ou BGGR (positions donnees par camera_sensor.cfa_offsets).
 *
 * Par carre 2x2 (R, G1, G2, B) :
 *   noir retire -> vignettage -> shaper (racine) -> table 3D tetraedrique
 *   -> grain -> reecriture (G1/G2 gardent leur ecart = detail).
 *
 * Profils : fichiers FRW2 generes par filmlab/tools/make_film_profiles.py, propres a
 * chaque modele (donnees spektrafilm, CC BY-SA 4.0).
 */
#ifndef FILM_CORE_H
#define FILM_CORE_H

/* Les fonctions de la boucle sont forcees en ligne : CHDK compile les modules avec
 * -fno-inline, ce qui ferait un appel de fonction par pixel. */
#define FILM_INLINE static inline __attribute__((always_inline))

#define FILM_GRAIN_BINS 256
#define FILM_HEADER     72
#define FILM_SHAPER_N   1025

typedef struct {
    const char           *name;
    const char           *platform;
    int                   n, bpp, black, white;
    const unsigned short *shaper;   /* 1025 : coordonnee Q8 */
    const unsigned short *lut;      /* n^3 x 3 : sortie en 2^(bpp-10)/16 de niveau RAW */
    const unsigned short *grain;    /* 3 x 256 : amplitude du grain */
} film_profile;

static int film_profile_size(int n)
{
    return FILM_HEADER + FILM_SHAPER_N * 2 + n * n * n * 3 * 2 + 3 * FILM_GRAIN_BINS * 2;
}

static int film_u16(const unsigned char *b, int o)
{
    return b[o] | (b[o + 1] << 8);
}

/* Lit l'en-tete (FILM_HEADER octets). Retourne n, ou 0 si ce n'est pas un profil. */
static int film_header_n(const unsigned char *b)
{
    int ver, n, bpp;
    if (b[0] != 'F' || b[1] != 'R' || b[2] != 'W' || b[3] != '2') return 0;
    ver = film_u16(b, 4);
    n   = film_u16(b, 6);
    bpp = film_u16(b, 40);
    if (ver != 2 || n < 2 || n > 33) return 0;
    if (bpp != 10 && bpp != 12 && bpp != 14) return 0;
    return n;
}

static int film_header_bpp(const unsigned char *b)      { return film_u16(b, 40); }

/* buf : fichier complet en memoire (aligne sur 2 octets). 1 = ok. Termine les chaines. */
static int film_parse(unsigned char *buf, int len, film_profile *p)
{
    int n;
    if (len < FILM_HEADER) return 0;
    n = film_header_n(buf);
    if (!n || len < film_profile_size(n)) return 0;
    buf[39] = 0;
    buf[71] = 0;
    p->name     = (const char *)buf + 8;
    p->platform = (const char *)buf + 48;
    p->n        = n;
    p->bpp      = film_u16(buf, 40);
    p->black    = film_u16(buf, 42);
    p->white    = film_u16(buf, 44);
    p->shaper   = (const unsigned short *)(buf + FILM_HEADER);
    p->lut      = p->shaper + FILM_SHAPER_N;
    p->grain    = p->lut + n * n * n * 3;
    return 1;
}

FILM_INLINE unsigned film_xs32(unsigned s)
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

FILM_INLINE void film_tetra(const film_profile *p, int cr, int cg, int cb, int *o)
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

/* shaper interpole : valeur RAW (noir retire) -> coordonnee Q8 */
FILM_INLINE int film_shape(const unsigned short *sh, int v, int s)
{
    int i = v >> s, f, i1;
    if (s == 0) return sh[i];
    f = v & ((1 << s) - 1);
    i1 = i + 1 < FILM_SHAPER_N ? i + 1 : FILM_SHAPER_N - 1;
    return sh[i] + (((sh[i1] - sh[i]) * f) >> s);
}

/* ---- empaquetage CHDK : 10 bits (8 px / 10 o), 12 bits (4 px / 6 o), 14 bits (8 px / 14 o) */
FILM_INLINE void film_unpack(const unsigned char *a, int *p, int bpp)
{
    if (bpp == 10) {
        p[0] = (a[1] << 2) | (a[0] >> 6);
        p[1] = ((a[0] & 0x3f) << 4) | (a[3] >> 4);
        p[2] = ((a[3] & 0x0f) << 6) | (a[2] >> 2);
        p[3] = ((a[2] & 0x03) << 8) | a[5];
        p[4] = (a[4] << 2) | (a[7] >> 6);
        p[5] = ((a[7] & 0x3f) << 4) | (a[6] >> 4);
        p[6] = ((a[6] & 0x0f) << 6) | (a[9] >> 2);
        p[7] = ((a[9] & 0x03) << 8) | a[8];
    } else if (bpp == 12) {
        p[0] = (a[1] << 4) | (a[0] >> 4);
        p[1] = ((a[0] & 0x0f) << 8) | a[3];
        p[2] = (a[2] << 4) | (a[5] >> 4);
        p[3] = ((a[5] & 0x0f) << 8) | a[4];
    } else {
        p[0] = (a[1] << 6) | (a[0] >> 2);
        p[1] = ((a[0] & 0x03) << 12) | (a[3] << 4) | (a[2] >> 4);
        p[2] = ((a[2] & 0x0f) << 10) | (a[5] << 2) | (a[4] >> 6);
        p[3] = ((a[4] & 0x3f) << 8) | a[7];
        p[4] = (a[6] << 6) | (a[9] >> 2);
        p[5] = ((a[9] & 0x03) << 12) | (a[8] << 4) | (a[11] >> 4);
        p[6] = ((a[11] & 0x0f) << 10) | (a[10] << 2) | (a[13] >> 6);
        p[7] = ((a[13] & 0x3f) << 8) | a[12];
    }
}

FILM_INLINE void film_pack(unsigned char *a, const int *p, int bpp)
{
    if (bpp == 10) {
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
    } else if (bpp == 12) {
        a[0] = ((p[0] & 0xf) << 4) | (p[1] >> 8);
        a[1] = p[0] >> 4;
        a[2] = p[2] >> 4;
        a[3] = p[1] & 0xff;
        a[4] = p[3] & 0xff;
        a[5] = ((p[2] & 0xf) << 4) | (p[3] >> 8);
    } else {
        a[0]  = ((p[0] & 0x3f) << 2) | (p[1] >> 12);
        a[1]  = p[0] >> 6;
        a[2]  = ((p[1] & 0xf) << 4) | (p[2] >> 10);
        a[3]  = (p[1] >> 4) & 0xff;
        a[4]  = ((p[2] & 3) << 6) | (p[3] >> 8);
        a[5]  = (p[2] >> 2) & 0xff;
        a[6]  = p[4] >> 6;
        a[7]  = p[3] & 0xff;
        a[8]  = (p[5] >> 4) & 0xff;
        a[9]  = ((p[4] & 0x3f) << 2) | (p[5] >> 12);
        a[10] = (p[6] >> 2) & 0xff;
        a[11] = ((p[5] & 0xf) << 4) | (p[6] >> 10);
        a[12] = p[7] & 0xff;
        a[13] = ((p[6] & 3) << 6) | (p[7] >> 8);
    }
}

FILM_INLINE int film_clip(int v, int lo, int hi)
{
    return v < lo ? lo : (v > hi ? hi : v);
}

/*
 * raw     : image RAW empaquetee (modifiee sur place)
 * rowlen  : octets par ligne ; rows, rowpix : dimensions en pixels
 * bpp     : 10, 12 ou 14 ; black, white : niveaux du capteur
 * cfa     : cfa[R], cfa[G1], cfa[G2], cfa[B] = position dans le carre (x + 2*y),
 *           cf. camera_sensor.cfa_offsets
 * grain   : 0 aucun, 1 leger, 2 normal, 3 fort ; vignette : 0..3
 * vcol    : tableau de rowpix/2 entiers (gains de colonne), requis si vignette > 0
 */
FILM_INLINE void film_process_bpp(unsigned char *raw, int rowlen, int rows, int rowpix, const int bpp,
                                 int black, int white, const int *cfa, const film_profile *p,
                                 int grain, int vignette, unsigned seed, int *vcol)
{
    const int s = bpp - 10;
    const int chunk_px = bpp == 12 ? 4 : 8;
    const int chunk_b = chunk_px * bpp / 8;
    const int w = (rowpix / chunk_px) * chunk_px / 2, h = rows / 2, vmax = white - black;
    const int k = film_vig_k[vignette & 3];
    int qy, qx, j, c;
    const int c0 = cfa[0], c1 = cfa[1], c2 = cfa[2], c3 = cfa[3];

    if (vignette)
        for (qx = 0; qx < w; qx++) vcol[qx] = film_vig_gain(qx, w, k);

    for (qy = 0; qy < h; qy++) {
        unsigned char *s0 = raw + (2 * qy) * rowlen;
        unsigned char *s1 = s0 + rowlen;
        unsigned st = (seed ^ (unsigned)(qy * 0x9E3779B9u)) | 1u;
        int vr = vignette ? film_vig_gain(qy, h, k) : 4096;

        for (qx = 0; qx < w; qx += chunk_px / 2, s0 += chunk_b, s1 += chunk_b) {
            int a[8], b[8];
            film_unpack(s0, a, bpp);
            film_unpack(s1, b, bpp);
            for (j = 0; j < chunk_px / 2; j++) {
                /* les 4 pixels du carre : position x + 2*y */
                int *px[4];
                int R, G1, G2, B, r, g1, g2, bl, g, o[3], det, o0, o1, o2;
                px[0] = &a[2 * j]; px[1] = &a[2 * j + 1];
                px[2] = &b[2 * j]; px[3] = &b[2 * j + 1];
                R = *px[c0]; G1 = *px[c1]; G2 = *px[c2]; B = *px[c3];

                r  = film_clip(R - black, 0, vmax);
                g1 = film_clip(G1 - black, 0, vmax);
                g2 = film_clip(G2 - black, 0, vmax);
                bl = film_clip(B - black, 0, vmax);
                g = (g1 + g2) >> 1;

                if (vignette) {
                    int gain = (vr * vcol[qx + j]) >> 12;
                    r = (r * gain) >> 12;
                    g = (g * gain) >> 12;
                    bl = (bl * gain) >> 12;
                }
                film_tetra(p, film_shape(p->shaper, r, s), film_shape(p->shaper, g, s),
                           film_shape(p->shaper, bl, s), o);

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

                o0 = (o[0] * (1 << s) + 8) >> 4;
                o1 = (o[1] * (1 << s) + 8) >> 4;
                o2 = (o[2] * (1 << s) + 8) >> 4;
                det = (G1 - G2) >> 1;
                if (R  > black) *px[c0] = film_clip(o0 + black, 0, white);
                if (G1 > black) *px[c1] = film_clip(o1 + det + black, 0, white);
                if (G2 > black) *px[c2] = film_clip(o1 - det + black, 0, white);
                if (B  > black) *px[c3] = film_clip(o2 + black, 0, white);
            }
            film_pack(s0, a, bpp);
            film_pack(s1, b, bpp);
        }
    }
}


/* Une copie de la boucle par format RAW : bpp et les decalages deviennent des constantes. */
static void film_process(unsigned char *raw, int rowlen, int rows, int rowpix, int bpp,
                         int black, int white, const int *cfa, const film_profile *p,
                         int grain, int vignette, unsigned seed, int *vcol)
{
    if (bpp == 10)
        film_process_bpp(raw, rowlen, rows, rowpix, 10, black, white, cfa, p, grain, vignette, seed, vcol);
    else if (bpp == 12)
        film_process_bpp(raw, rowlen, rows, rowpix, 12, black, white, cfa, p, grain, vignette, seed, vcol);
    else
        film_process_bpp(raw, rowlen, rows, rowpix, 14, black, white, cfa, p, grain, vignette, seed, vcol);
}

#endif
