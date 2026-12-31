"""Everything that depends on the language of the videos. config.yaml picks one with channel.language; each storyboard remembers its own."""
from .util import config

EN = dict(
    name="English", tts="en-us", youtube="en", voices=["af_heart", "am_michael", "af_bella", "am_fenrir"], sources="Sources",
    small="a an of the to is it in on at by so or and for your you as if",
    numbers="two three four five six seven eight nine ten twenty thirty hundred thousand million billion percent zero",
    footer="Animated in 3D with Blender. Narrated by a synthetic voice. For education only, not medical advice.",
    style="")
PT_BR = dict(
    name="Brazilian Portuguese", tts="pt-br", youtube="pt-BR", voices=["pf_dora", "pm_alex"], sources="Fontes",
    small="a o as os um uma de do da dos das e é em no na nos nas ao à que se por com seu sua para pra ou já",
    numbers="dois duas três quatro cinco seis sete oito nove dez doze quinze vinte trinta quarenta cinquenta sessenta setenta oitenta noventa cem cento mil milhão milhões bilhão bilhões zero",
    footer="Animação 3D feita com Blender. Narração com voz sintética. Conteúdo educativo, não substitui orientação médica.",
    style="""Everything the viewer hears or reads (narration, title, description, hashtags, keywords, text3d) must be in natural, everyday Brazilian Portuguese, with all accents: "você", never "tu"; Brazilian words and spelling, never European Portuguese; metric units and a decimal comma. Think in Portuguese, never translate English sentences word by word. Sources and quotes stay in their original language. Field names, ids and technical values stay in English.""")
LANGS = {"en": EN, "pt-br": PT_BR}


def current():
    code = str(config()["channel"].get("language", "en")).lower()
    return code if code in LANGS else "en"


def of(board):
    return LANGS[board.get("language", "en")]
