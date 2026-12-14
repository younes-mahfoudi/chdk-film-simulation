"""Intègre le module « Film » dans une copie des sources CHDK (1.7.0).

Usage : python integrate.py CHEMIN/chdk
Idempotent : peut être relancé, chaque modification n'est faite qu'une fois.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARK = "/* FILM_MODULE */"

# Textes du menu : (identifiant CHDK, anglais, francais). Numeros apres ceux de CHDK 1.7.0.
FILM_LANG_FIRST = 688
FILM_LANG = [
    ("LANG_MENU_FILM_TITLE",    "Film simulation", "Simulation pellicule"),
    ("LANG_MENU_FILM_ENABLE",   "Enable",          "Activer"),
    ("LANG_MENU_FILM_STOCK",    "Film stock",      "Pellicule"),
    ("LANG_MENU_FILM_GRAIN",    "Grain",           "Grain"),
    ("LANG_MENU_FILM_VIGNETTE", "Vignetting",      "Vignettage"),
    ("LANG_MENU_FILM_TIME",     "Processing time", "Temps de calcul"),
    ("LANG_MENU_FILM_LIGHT",    "Light",           "L\u00e9ger"),
    ("LANG_MENU_FILM_MEDIUM",   "Medium",          "Moyen"),
    ("LANG_MENU_FILM_STRONG",   "Strong",          "Fort"),
    ("LANG_MENU_FILM_NONE",     "(none)",          "(aucune)"),
    ("LANG_MENU_FILM_ERROR",    "error",           "erreur"),
]


def edit(path: Path, anchor: str, insert: str, after: bool = True) -> None:
    text = path.read_text("latin-1")
    probe = [ln.strip() for ln in insert.strip().splitlines() if ln.strip() and MARK not in ln][0]
    if probe in text:  # déjà intégré
        return
    if text.count(anchor) != 1:
        raise SystemExit(f"{path}: ancre introuvable ou ambiguë : {anchor!r}")
    text = text.replace(anchor, anchor + insert if after else insert + anchor)
    path.write_text(text, "latin-1")


def main() -> None:
    src = Path(sys.argv[1])
    for f in ("film.c", "film.h", "film_core.h"):
        shutil.copy(HERE / f, src / "modules" / f)

    # 1. réglages (conf)
    edit(src / "include/conf.h", "\n} Conf;", f"""
    {MARK}
    int film_enable;
    int film_index;
    int film_grain;
    int film_vignette;
""", after=False)
    edit(src / "core/conf.c", "    CONF_INFO(999, conf.script_allow_lua_native_calls,", f"""    {MARK}
    CONF_INFO(900, conf.film_enable,                            CONF_DEF_VALUE, i:0),
    CONF_INFO(901, conf.film_index,                             CONF_DEF_VALUE, i:0),
    CONF_INFO(902, conf.film_grain,                             CONF_DEF_VALUE, i:2),
    CONF_INFO(903, conf.film_vignette,                          CONF_DEF_VALUE, i:0),

""", after=False)
    edit(src / "core/conf.c", "    conf.curve_enable = 0;\n", f"""    {MARK}
    conf.film_enable = 0;
""")

    # 2. chargement du module
    edit(src / "core/modules.h", '#include "curves.h"\n', f"""
{MARK}
#include "film.h"
""")
    edit(src / "core/modules.c", "/************* DYNAMIC LIBRARY GRIDS ******/", f"""{MARK}
/************* DYNAMIC LIBRARY FILM ******/

#define MODULE_NAME_FILM "film.flt"

extern libfilm_sym default_libfilm;

module_handler_t h_film =
{{
    (base_interface_t**)&libfilm,
    &default_libfilm.base,
    FILM_VERSION,
    MODULE_NAME_FILM
}};

static int module_film_load()
{{
    if (camera_sensor.bits_per_pixel == 10 || camera_sensor.bits_per_pixel == 12
        || camera_sensor.bits_per_pixel == 14)
        return module_load(&h_film);
    return 0;
}}

static void default_film_apply()
{{
    if (conf.film_enable && module_film_load())
        libfilm->film_apply();
}}
static int default_film_count()
{{
    if (module_film_load())
        return libfilm->film_count();
    return 0;
}}
static const char* default_film_name(int idx)
{{
    if (module_film_load())
        return libfilm->film_name(idx);
    return "?";
}}
static int default_film_last_ms()
{{
    return 0;
}}

libfilm_sym default_libfilm =
{{
    {{ 0,0,0,0,0 }},
    default_film_apply,
    default_film_count,
    default_film_name,
    default_film_last_ms
}};

libfilm_sym* libfilm = &default_libfilm;

""", after=False)

    # 3. crochet RAW (avant les courbes, aux deux endroits)
    raw = src / "core/raw.c"
    text = raw.read_text("latin-1")
    if MARK not in text:
        old1 = "#ifdef OPT_CURVES\n        if (conf.curve_enable)\n            libcurves->curve_apply();\n#endif"
        new1 = ("#ifdef OPT_CURVES\n        " + MARK + "\n        if (conf.film_enable)\n"
                "            libfilm->film_apply();\n        if (conf.curve_enable)\n"
                "            libcurves->curve_apply();\n#endif")
        old2 = "#ifdef OPT_CURVES\n    if (conf.curve_enable)\n        libcurves->curve_apply();\n#endif"
        new2 = ("#ifdef OPT_CURVES\n    " + MARK + "\n    if (conf.film_enable)\n        libfilm->film_apply();\n"
                "    if (conf.curve_enable)\n        libcurves->curve_apply();\n#endif")
        assert text.count(old1) == 1 and text.count(old2) == 1, "raw.c : ancres"
        text = text.replace(old1, new1).replace(old2, new2)
        raw.write_text(text, "latin-1")

    # 4. menu: Enhanced Photo Operations > Film simulation
    gui = src / "core/gui.c"
    edit(gui, "static CMenu curve_submenu = {0x85,LANG_MENU_CURVE_PARAM_TITLE, curve_submenu_items };\n", f"""
{MARK}
static const char* gui_film_film_enum(int change, __attribute__ ((unused))int arg)
{{
    int n = libfilm->film_count();
    if (n <= 0) return lang_str(LANG_MENU_FILM_NONE);
    if (conf.film_index < 0 || conf.film_index >= n) conf.film_index = 0;
    gui_enum_value_change(&conf.film_index, change, n);
    return libfilm->film_name(conf.film_index);
}}

static const char* gui_film_time_enum(__attribute__ ((unused))int change, __attribute__ ((unused))int arg)
{{
    static char buf[16];
    int ms = libfilm->film_last_ms();
    if (ms < 0) return lang_str(LANG_MENU_FILM_ERROR);
    sprintf(buf, "%d ms", ms);
    return buf;
}}

static const char* gui_film_grain_modes[] = {{ "Off", (char*)LANG_MENU_FILM_LIGHT, "Normal", (char*)LANG_MENU_FILM_STRONG }};
static const char* gui_film_vig_modes[] = {{ "Off", (char*)LANG_MENU_FILM_LIGHT, (char*)LANG_MENU_FILM_MEDIUM, (char*)LANG_MENU_FILM_STRONG }};

static CMenuItem film_submenu_items[] = {{
    MENU_ITEM   (0x5c,LANG_MENU_FILM_ENABLE,                  MENUITEM_BOOL,      &conf.film_enable,      0 ),
    MENU_ITEM   (0x85,LANG_MENU_FILM_STOCK,                   MENUITEM_ENUM,      gui_film_film_enum,     &conf.film_index ),
    MENU_ENUM2  (0x5f,LANG_MENU_FILM_GRAIN,                   &conf.film_grain,   gui_film_grain_modes ),
    MENU_ENUM2  (0x5f,LANG_MENU_FILM_VIGNETTE,                &conf.film_vignette, gui_film_vig_modes ),
    MENU_ITEM   (0x5f,LANG_MENU_FILM_TIME,                    MENUITEM_ENUM,      gui_film_time_enum,     0 ),
    MENU_ITEM   (0x51,LANG_MENU_BACK,                      MENUITEM_UP,        0,                      0 ),
    {{0}}
}};

static CMenu film_submenu = {{0x85,LANG_MENU_FILM_TITLE, film_submenu_items }};
""")
    edit(gui, "    MENU_ITEM   (0x85,LANG_MENU_CURVE_PARAM,                MENUITEM_SUBMENU,       &curve_submenu,                     0 ),\n", f"""    {MARK}
    MENU_ITEM   (0x85,LANG_MENU_FILM_TITLE,              MENUITEM_SUBMENU,       &film_submenu,                      0 ),
""")

    # 4b. textes du menu dans les fichiers de langue de CHDK (anglais integre, francais)
    lang_h = src / "core/gui_lang.h"
    text = lang_h.read_text("latin-1")
    if "LANG_MENU_FILM_TITLE" not in text:
        ids = "".join(f"#define {name:<40}{FILM_LANG_FIRST + i}\n" for i, (name, _, _) in enumerate(FILM_LANG))
        last = FILM_LANG_FIRST + len(FILM_LANG) - 1
        old = "#define GUI_LANG_ITEMS                          687\n"
        assert old in text, "gui_lang.h : GUI_LANG_ITEMS"
        text = text.replace(old, f"{MARK}\n{ids}\n#define GUI_LANG_ITEMS                          {last}\n")
        lang_h.write_text(text, "latin-1")
    for fname, col in (("english.lng", 1), ("french.lng", 2)):
        lng = src / "CHDK/LANG" / fname
        raw = lng.read_bytes()
        if b"FILM_MODULE" in raw:
            continue
        nl = b"\r\n" if b"\r\n" in raw else b"\n"
        lines = [f"// {MARK}"] + [f'{FILM_LANG_FIRST + i} "{row[col]}"' for i, row in enumerate(FILM_LANG)]
        add = nl.join(ln.encode("cp1252") for ln in lines) + nl
        if not raw.endswith(nl):
            raw += nl
        lng.write_bytes(raw + add)

    # 5. compilation du module
    mk = src / "modules/Makefile"
    text = mk.read_text("latin-1")
    if "film.flt" not in text:
        text = text.replace("$Orawevhst.flt\n", "$Orawevhst.flt $Ofilm.flt\n", 1)
        text = text.replace("$Ocurves.flt: $Ocurves.o\n", "$Ocurves.flt: $Ocurves.o\n$Ofilm.flt: $Ofilm.o\n", 1)
        assert "film.flt" in text and "$Ofilm.flt: $Ofilm.o" in text, "Makefile"
    if "FILM_FAST" not in text:
        # boucle de calcul : mode ARM (pas Thumb) et -O2 (CHDK compile les modules en -Os)
        text = text.replace("$Onothumb.o: nothumb.c\n",
                            "# FILM_FAST\n$Ofilm.o: film.c film_core.h\n"
                            "\t@echo $< '->' $@\n"
                            "\t$(CC) $(CFLAGS) -marm -O2 -nostdinc -c -o $@ $<\n\n"
                            "$Onothumb.o: nothumb.c\n", 1)
        assert "FILM_FAST" in text, "Makefile (FILM_FAST)"
    mk.write_text(text, "latin-1")
    print("intégration OK")


if __name__ == "__main__":
    main()
