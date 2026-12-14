/*
 * Module CHDK "Film" : simulation de pellicule (Kodak, Fuji...) dans l'appareil.
 *
 * Applique un profil de pellicule (fichiers .FLM du dossier A/CHDK/FILMS) au RAW (10, 12 ou 14 bits),
 * juste avant que l'appareil fabrique le JPEG (meme crochet que les courbes CHDK).
 * Seuls les profils generes pour ce modele (meme nom de plateforme CHDK) sont proposes.
 * Le calcul lui-meme est dans film_core.h (verifie bit pour bit contre filmlab).
 */
#include "camera_info.h"
#include "conf.h"
#include "raw.h"
#include "dirent.h"
#include "clock.h"

#include "film.h"
#include "module_def.h"
#include "film_core.h"

#define MAX_FILMS 16

static char film_files[MAX_FILMS][16];
static char film_names[MAX_FILMS][32];
static int  film_n = -1;            // -1 = repertoire pas encore lu

static unsigned char *prof_buf = 0;
static film_profile   prof;
static int            prof_idx = -1;
static int            last_ms = 0;

static int has_flm_ext(const char *s)
{
    int l = strlen(s);
    if (l < 5) return 0;
    s += l - 4;
    return s[0] == '.' && (s[1] == 'F' || s[1] == 'f') && (s[2] == 'L' || s[2] == 'l') && (s[3] == 'M' || s[3] == 'm');
}

static void film_scan()
{
    DIR *d;
    struct dirent *de;
    char path[64];
    unsigned char head[FILM_HEADER];

    film_n = 0;
    d = opendir(FILM_DIR);
    if (!d) return;
    while ((de = readdir(d)) != 0 && film_n < MAX_FILMS)
    {
        FILE *f;
        int i, ok = 0;
        if (de->d_name[0] == '.' || !has_flm_ext(de->d_name) || strlen(de->d_name) >= 16) continue;
        sprintf(path, "%s/%s", FILM_DIR, de->d_name);
        f = fopen(path, "rb");
        if (!f) continue;
        if (fread(head, 1, FILM_HEADER, f) == FILM_HEADER && film_header_n(head)
            && film_header_bpp(head) == camera_sensor.bits_per_pixel)
        {
            head[FILM_HEADER - 1] = 0;
            ok = strcmp((char *)head + 48, camera_info.platform) == 0;
        }
        fclose(f);
        if (!ok) continue;
        head[39] = 0;
        // insertion triee par nom de fichier
        for (i = film_n; i > 0 && strcmp(film_files[i - 1], de->d_name) > 0; i--)
        {
            strcpy(film_files[i], film_files[i - 1]);
            strcpy(film_names[i], film_names[i - 1]);
        }
        strcpy(film_files[i], de->d_name);
        strncpy(film_names[i], (char *)head + 8, 31);
        film_names[i][31] = 0;
        film_n++;
    }
    closedir(d);
}

static void film_free()
{
    if (prof_buf) free(prof_buf);
    prof_buf = 0;
    prof_idx = -1;
}

static int film_load(int idx)
{
    char path[64];
    unsigned char head[FILM_HEADER];
    FILE *f;
    int n, size;

    if (prof_buf && prof_idx == idx) return 1;
    film_free();
    if (film_n < 0) film_scan();
    if (idx < 0 || idx >= film_n) return 0;

    sprintf(path, "%s/%s", FILM_DIR, film_files[idx]);
    f = fopen(path, "rb");
    if (!f) return 0;
    if (fread(head, 1, FILM_HEADER, f) != FILM_HEADER || (n = film_header_n(head)) == 0) { fclose(f); return 0; }
    fclose(f);

    size = film_profile_size(n);
    prof_buf = malloc(size);
    if (!prof_buf) return 0;
    f = fopen(path, "rb");
    if (!f || fread(prof_buf, 1, size, f) != (unsigned)size || !film_parse(prof_buf, size, &prof))
    {
        if (f) fclose(f);
        film_free();
        return 0;
    }
    fclose(f);
    prof_idx = idx;
    return 1;
}

//-------------------------------------------------------------------

void film_apply()
{
    int t0, *vcol = 0, cfa[4], c;

    if (!conf.film_enable) return;
    if (camera_sensor.bits_per_pixel != 10 && camera_sensor.bits_per_pixel != 12
        && camera_sensor.bits_per_pixel != 14) return;
    if (!film_load(conf.film_index)) { last_ms = -1; return; }

    if (conf.film_vignette)
    {
        vcol = malloc(sizeof(int) * (camera_sensor.raw_rowpix / 2));
        if (!vcol) { last_ms = -1; return; }
    }
    // position de R, G1, G2, B dans le carre 2x2 (x + 2*y)
    for (c = 0; c < 4; c++)
        cfa[c] = camera_sensor.cfa_offsets[c][0] + 2 * camera_sensor.cfa_offsets[c][1];
    t0 = get_tick_count();
    film_process((unsigned char *)get_raw_image_addr(), camera_sensor.raw_rowlen,
                 camera_sensor.raw_rows, camera_sensor.raw_rowpix, camera_sensor.bits_per_pixel,
                 camera_sensor.black_level, camera_sensor.white_level, cfa,
                 &prof, conf.film_grain & 3, conf.film_vignette & 3, (unsigned)t0, vcol);
    last_ms = get_tick_count() - t0;
    if (vcol) free(vcol);
}

int film_count()
{
    if (film_n < 0) film_scan();
    return film_n;
}

const char* film_name(int idx)
{
    if (film_n < 0) film_scan();
    if (idx < 0 || idx >= film_n) return "?";
    return film_names[idx];
}

int film_last_ms()
{
    return last_ms;
}

/***************** BEGIN OF AUXILARY PART *********************
ATTENTION: DO NOT REMOVE OR CHANGE SIGNATURES IN THIS SECTION
**************************************************************/

int _module_unloader()
{
    film_free();
    return 0;
}

int _module_can_unload()
{
    return conf.film_enable == 0;
}

/******************** Module Information structure ******************/

libfilm_sym _libfilm =
{
    {
         0, _module_unloader, _module_can_unload, 0, 0
    },

    film_apply,
    film_count,
    film_name,
    film_last_ms
};

ModuleInfo _module_info =
{
    MODULEINFO_V1_MAGICNUM,
    sizeof(ModuleInfo),
    FILM_VERSION,               // Module version

    ANY_CHDK_BRANCH, 0, OPT_ARCHITECTURE,  // Requirements of CHDK version
    ANY_PLATFORM_ALLOWED,       // Specify platform dependency

    (int32_t)"Film simulation (dll)",
    MTYPE_EXTENSION,            // Simulation de pellicule sur le RAW

    &_libfilm.base,

    CONF_VERSION,               // CONF version
    ANY_VERSION,                // CAM SCREEN version
    CAM_SENSOR_VERSION,         // CAM SENSOR version
    ANY_VERSION,                // CAM INFO version

    0,
};

/*************** END OF AUXILARY PART *******************/
