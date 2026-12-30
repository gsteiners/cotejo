"""The dates in what is cited, which the finder of notes has to know too: a day that begins a line is no number of a note."""

import re

YEAR = r"(?:1[4-9]\d\d|20[0-4]\d)"
MONTH = (
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan\.?|Feb\.?|Mar\.?|Apr\.?|Aug\.?|Sept?\.?|Oct\.?|Nov\.?|Dec\.?|"
    r"janeiro|fevereiro|março|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro|jan\.?|fev\.?|mar\.?|abr\.?|mai\.?|jun\.?|jul\.?|ago\.?|set\.?|out\.?|nov\.?|dez\.?|"
    r"enero|febrero|marzo|mayo|junio|julio|septiembre|octubre|noviembre|diciembre)"
)
DAY_FIRST_RE = re.compile(rf"[^\w\n]{{0,2}}(?:0?[1-9]|[12]\d|3[01])[ºo°]?\s+(?:de\s+)?{MONTH},?(?:\s+(?:de\s+)?{YEAR}\b|\s*$)", re.I)  # `1 January 1862, in`, or with the year in the next line
