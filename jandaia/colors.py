"""Cores de destaque que a pessoa pode escolher em Ajustes.

Para criar uma cor, acrescente uma linha em COLORS. "Atenção" precisa continuar
diferente do destaque: por isso ela faz parte de cada opção.
"""

from . import options

DEFAULT = "orange"
NAMES = ("accent_color", "accent_bg_color", "accent_fg_color", "hero_middle", "hero_end",
         "notice_bg", "notice_fg", "attention_bg", "attention_fg")
COLORS = {
    "orange": ("Laranja", ("#f58a55", "#e8622c", "#1a0c05", "#33201a", "#7a3518",
                           "#40251a", "#fdeee6", "#f7b733", "#17201c")),
    "yellow": ("Amarelo", ("#f7b733", "#f7b733", "#1c1503", "#302817", "#6e5218",
                           "#3a2f17", "#fdf5e0", "#e8622c", "#1a0c05")),
    "blue": ("Azul", ("#4cc3e0", "#2ba6c6", "#04151a", "#172b33", "#1b586b",
                      "#17333d", "#e3f5fa", "#f7b733", "#17201c")),
}


def chosen():
    saved = options.get("color")
    return saved if isinstance(saved, str) and saved in COLORS else DEFAULT


def css(key):
    return "\n".join(f"@define-color {name} {value};" for name, value in zip(NAMES, COLORS[key][1]))
