/* Test PC du calcul pellicule : film_process sur un RAW empaquete.
 * Usage : test_film PROFIL.FLM entree.raw sortie.raw rowpix rows bpp black white cfa grain vignette seed
 *   cfa : motif CHDK (cam_CFAPattern), ex. 0x02010100 pour RGGB
 */
#include <stdio.h>
#include <stdlib.h>
#include "../film_core.h"

static unsigned char *slurp(const char *path, long *len)
{
    FILE *f = fopen(path, "rb");
    unsigned char *b;
    if (!f) { perror(path); exit(1); }
    fseek(f, 0, SEEK_END); *len = ftell(f); fseek(f, 0, SEEK_SET);
    b = malloc(*len + 2);
    if (fread(b, 1, *len, f) != (size_t)*len) { perror("read"); exit(1); }
    fclose(f);
    return b;
}

/* positions R, G1, G2, B (x + 2*y), comme camera_sensor.cfa_offsets (core/camera_info.c) */
static int cfa_positions(unsigned pattern, int *pos)
{
    static const int tab[4][5] = {
        { 0x02010100, 0, 1, 2, 3 },   /* R G / G B */
        { 0x01020001, 1, 0, 3, 2 },   /* G R / B G */
        { 0x01000201, 2, 0, 3, 1 },   /* G B / R G */
        { 0x00010102, 3, 1, 2, 0 },   /* B G / G R */
    };
    int i;
    for (i = 0; i < 4; i++)
        if ((unsigned)tab[i][0] == pattern) {
            pos[0] = tab[i][1]; pos[1] = tab[i][2]; pos[2] = tab[i][3]; pos[3] = tab[i][4];
            return 1;
        }
    return 0;
}

int main(int argc, char **argv)
{
    long plen, rlen;
    unsigned char *pb, *raw;
    film_profile p;
    int rowpix, rows, bpp, black, white, grain, vig, *vcol, cfa[4], rowlen;
    unsigned seed;
    FILE *f;

    if (argc != 13) { fprintf(stderr, "usage\n"); return 2; }
    pb = slurp(argv[1], &plen);
    if (!film_parse(pb, (int)plen, &p)) { fprintf(stderr, "profil invalide\n"); return 1; }
    raw = slurp(argv[2], &rlen);
    rowpix = atoi(argv[4]); rows = atoi(argv[5]); bpp = atoi(argv[6]);
    black = atoi(argv[7]); white = atoi(argv[8]);
    if (!cfa_positions((unsigned)strtoul(argv[9], 0, 0), cfa)) { fprintf(stderr, "cfa\n"); return 1; }
    grain = atoi(argv[10]); vig = atoi(argv[11]); seed = (unsigned)strtoul(argv[12], 0, 0);
    rowlen = rowpix * bpp / 8;
    if (rlen != (long)rowlen * rows) { fprintf(stderr, "taille RAW\n"); return 1; }
    vcol = malloc(sizeof(int) * rowpix / 2);
    film_process(raw, rowlen, rows, rowpix, bpp, black, white, cfa, &p, grain, vig, seed, vcol);
    f = fopen(argv[3], "wb");
    fwrite(raw, 1, rlen, f);
    fclose(f);
    printf("ok %s %s n=%d bpp=%d\n", p.name, p.platform, p.n, p.bpp);
    return 0;
}
