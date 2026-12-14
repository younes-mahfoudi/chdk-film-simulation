/* Test PC du calcul pellicule : film_process sur un RAW empaquete.
 * Usage : test_film PROFIL.FLM entree.raw sortie.raw rowpix rows black grain vignette seed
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

int main(int argc, char **argv)
{
    long plen, rlen;
    unsigned char *pb, *raw;
    film_profile p;
    int rowpix, rows, black, grain, vig, *vcol;
    unsigned seed;
    FILE *f;

    if (argc != 10) { fprintf(stderr, "usage\n"); return 2; }
    pb = slurp(argv[1], &plen);
    if (!film_parse(pb, (int)plen, &p)) { fprintf(stderr, "profil invalide\n"); return 1; }
    raw = slurp(argv[2], &rlen);
    rowpix = atoi(argv[4]); rows = atoi(argv[5]); black = atoi(argv[6]);
    grain = atoi(argv[7]); vig = atoi(argv[8]); seed = (unsigned)strtoul(argv[9], 0, 0);
    if (rlen != (long)rowpix * rows * 10 / 8) { fprintf(stderr, "taille RAW\n"); return 1; }
    vcol = malloc(sizeof(int) * rowpix / 2);
    film_process(raw, rowpix * 10 / 8, rows, rowpix, black, &p, grain, vig, seed, vcol);
    f = fopen(argv[3], "wb");
    fwrite(raw, 1, rlen, f);
    fclose(f);
    printf("ok %s n=%d\n", p.name, p.n);
    return 0;
}
