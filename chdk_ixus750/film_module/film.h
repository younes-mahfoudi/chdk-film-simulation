#ifndef FILM_H
#define FILM_H

#include "flt.h"

#define FILM_DIR "A/CHDK/FILMS"

// Update version if changes are made to the module interface
#define FILM_VERSION            {1,0}

typedef struct
{
    base_interface_t    base;

    void        (*film_apply)();            // applique la pellicule au RAW (crochet raw.c)
    int         (*film_count)();            // nombre de profils dans A/CHDK/FILMS
    const char* (*film_name)(int idx);      // nom affiche du profil idx
    int         (*film_last_ms)();          // duree du dernier calcul (ms), -1 = erreur
} libfilm_sym;

extern libfilm_sym* libfilm;

#endif
