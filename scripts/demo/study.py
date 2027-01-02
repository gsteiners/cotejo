"""What somebody would have done with the library: highlights and codes, currents, hypotheses, a reading note, goals and through lines. All invented, and in Portuguese.

A passage is found by its words, which are those of `texts/`: a change there that loses one stops everything, and says which.
"""

from typing import Dict, List, NamedTuple, Tuple

IDEA, FACT, QUOTE, DOUBT = "#ffd400", "#2ea8e5", "#5fb236", "#ff6666"  # what each colour is for, which the reading notes say


class Mark(NamedTuple):
    words: str
    color: str
    codes: Tuple[str, ...]
    comment: str = ""
    essential: bool = False


CODES = {  # name: (colour, memo)
    "trabalho/salários": ("#ff6666", "O que se pagou, a quem e por quê. Não inclui as multas."),
    "trabalho/horas": ("#f19837", "Hora de chegar, hora de sair, ensaio e descanso."),
    "trabalho/multas": ("#e56eee", ""),
    "palco/ponto": ("#5fb236", "O ponto e a caixa dele. Tudo o que fala de Tavares e de Cobbold entra aqui."),
    "palco/cenário": ("#2ea8e5", ""),
    "palco/luz": ("#ffd400", "Velas e gás. Serve à hipótese do relógio."),
    "público/galeria": ("#a28ae5", ""),
    "público/bilheteria": ("#a28ae5", "Preços, cartazes e entradas de favor."),
    "viagem/estrada": ("#aaaaaa", ""),
    "fontes/papéis": ("#2ea8e5", "Livros de contas, cartas e inventários: o que ficou, e por quê."),
}

MARKS: Dict[str, List[Mark]] = {
    "restelo": [
        Mark("Quem trabalhava ali passava quatro horas dobrado, com os joelhos contra a madeira, e ouvia o aplauso como se ouve a chuva em um porão.", QUOTE, ("palco/ponto", "trabalho/horas"), "Serve para abrir o capítulo 2."),
        Mark("O ponto é a memória que a plateia não deve ouvir.", QUOTE, ("palco/ponto",), "", True),
        Mark("No Largo, o ponto não era pago para ser esquecido: era esquecido, e por isso era mal pago.", IDEA, ("palco/ponto", "trabalho/salários"), "Inverte a tese da Quillmoor. Comparar com a p. 12 dela.", True),
        Mark("Ninguém o chamava de trabalho.", IDEA, ("trabalho/horas",)),
        Mark("Entre 1870 e 1880, dezenove nomes passaram pela função de segundo ponto no Largo, e só um chegou a primeiro.", FACT, ("palco/ponto", "trabalho/salários"), "Conferir na caixa 17."),
        Mark("registra atrasos de dez minutos e de duas horas com o mesmo valor", FACT, ("trabalho/multas", "trabalho/horas")),
        Mark("Uma noite de casa cheia rendia, em 1872, o bastante para pagar o coro por um mês. Não pagava.", QUOTE, ("trabalho/salários",)),
        Mark("Descansar era um verbo que o regulamento não conhecia.", QUOTE, ("trabalho/horas", "trabalho/multas"), "Citada no capítulo 1.", True),
        Mark("Pode ser que todos tivessem aprendido, e pode ser que já não houvesse de onde descontar.", DOUBT, ("trabalho/multas",), "Dá para saber? Ver se os salários caem no fim da temporada."),
        Mark("90 mil-réis para um, 35 para o outro", FACT, ("trabalho/salários",)),
        Mark("Ele respondeu uma, para dizer que os livros eram do teatro, e a letra, dele.", QUOTE, ("palco/ponto", "fontes/papéis")),
        Mark("Mudou de lugar, e deixou de receber.", IDEA, ("palco/ponto", "público/galeria"), "A galeria sopra de graça o que o ponto soprava por salário."),
    ],
    "quillmoor": [
        Mark("The prompter was paid to be forgotten.", QUOTE, ("palco/ponto",), "A Restelo discorda desta frase.", True),
        Mark("for eleven seasons the clerk spelled his name in four ways", FACT, ("palco/ponto", "fontes/papéis")),
        Mark("He was still at eighteen shillings in 1874, when he asked in writing whether the figure had been engraved.", FACT, ("trabalho/salários", "palco/ponto")),
        Mark("Silence was the one skill the house never listed among its wages.", QUOTE, ("trabalho/salários", "palco/ponto"), "", True),
        Mark("Here the clock came in with the gas, which was paid by the hour.", IDEA, ("palco/luz", "trabalho/horas"), "É a hipótese do relógio.", True),
        Mark("They thought of themselves as creditors.", QUOTE, ("trabalho/salários",)),
        Mark("I have not been able to learn what the crosses mean.", DOUBT, ("fontes/papéis",), "Tavares fazia marcas parecidas?"),
        Mark("Orme decided it badly on at least nine occasions", FACT, ("palco/luz", "trabalho/multas")),
        Mark("five of the nineteen cloths that survive have a name on the back", FACT, ("palco/cenário",)),
        Mark("those behind the cloth listened to it every night", IDEA, ("público/galeria",)),
        Mark("In the towns the bills promised the company “complete from Ellerford”.", FACT, ("viagem/estrada", "público/bilheteria")),
        Mark("Cobbold was offered the post of doorkeeper, at eighteen shillings.", QUOTE, ("trabalho/salários", "palco/ponto")),
    ],
    "pintassilgo": [
        Mark("O cartaz prometia o que o contrato negava.", QUOTE, ("público/bilheteria",), "", True),
        Mark("a direção preferia emendar o papel a pagar outra tiragem", FACT, ("público/bilheteria", "fontes/papéis")),
        Mark("A bilheteria era o primeiro arquivo da noite.", QUOTE, ("público/bilheteria", "fontes/papéis"), "", True),
        Mark("Os borderôs mostram a galeria cheia justamente nas semanas de pagamento.", FACT, ("público/galeria", "trabalho/salários"), "Contra Louzeiro."),
        Mark("às oito da noite, muitos ofícios da cidade ainda não tinham fechado", IDEA, ("trabalho/horas", "público/galeria")),
        Mark("em 1872, as entradas vendidas valiam quase um décimo da folha", FACT, ("trabalho/salários", "público/bilheteria")),
        Mark("As companhias pobres guardam os papéis de quem lhes deve.", QUOTE, ("fontes/papéis",)),
    ],
}
FIGURE = ("quillmoor", "Figure 1. The stage", ("palco/cenário", "palco/luz"), "A planta do palco: o homem do gás fica longe da caixa do ponto.")

# In the other works, what has one of these words gets that code. Only the first ones of each work, as in a first reading.
BY_WORD: List[Tuple[str, str, str]] = [
    (r"sal[áa]rio|folha de pagamento|recebiam|wages|pay list|paid by the", "trabalho/salários", FACT), (r"multa|\bfines?\b|regulamento|rules of", "trabalho/multas", FACT), (r"ensaio|horas|rehears|hours", "trabalho/horas", IDEA),
    (r"\btela\b|cen[áa]rio|pintor|canvas|painted|painter|backcloth", "palco/cenário", FACT), (r"\bg[áa]s\b|velas|gaslight|\bgas\b|lamps|candle", "palco/luz", FACT), (r"galeria|assobiar|gallery|whistling", "público/galeria", IDEA),
    (r"camarote|fila da|bench|the doors", "público/bilheteria", FACT), (r"bagagem|estrada|vilas|baggage|road|villages", "viagem/estrada", IDEA), (r"invent[áa]rio|cadernos|cartas|inventory|letters|ledger", "fontes/papéis", FACT),
]
AT_MOST = 7

NOTES = {
    "restelo": "<h2>Do que trata</h2><p>O ponto do Teatro do Largo entre 1866 e 1904, pelos livros de contas e pelas cartas de Joaquim Tavares.</p>"
    "<h2>Para a dissertação</h2><ul><li>O ponto era <em>mal pago porque esquecido</em>, e não pago para ser esquecido.</li><li>O regulamento não tem a palavra descanso.</li><li>As multas somem no fim da temporada.</li></ul>"
    "<h2>Perguntas</h2><ul><li>Os salários caem no fim da temporada? Isso explicaria as multas.</li><li>Onde estão os onze livros que Tavares levou?</li></ul>"
    "<p><strong>Cores:</strong> amarelo é ideia, azul é dado, verde é para citar, vermelho é dúvida.</p>",
    "quillmoor": "<h2>Do que trata</h2><p>Quatro trabalhadores do Theatre Royal de Ellerford. Interessa sobretudo Henry Cobbold, o ponto.</p>"
    "<h2>Para a comparação</h2><ul><li>Cobbold passou treze anos com o mesmo salário.</li><li>O relógio entrou com o gás, pago por hora. No Largo havia velas.</li></ul>",
}

CURRENTS: List[Tuple[str, str, str, str, List[str]]] = [  # name, the one it is in, description, colour, authors
    ("História social do palco", "", "Quem trabalhava no teatro, e em que condições.", "#5fb236", []),
    ("História do trabalho teatral", "História social do palco", "Salários, horas e multas, a partir das contas das casas.", "#5fb236", ["Ana Serrado", "Edith Larkmoor", "Bento Louzeiro", "Iara Moscoso", "Harriet Quillmoor", "Gilda Restelo"]),
    ("Estudos de público", "História social do palco", "A galeria, a bilheteria e a imprensa.", "#a28ae5", ["Judith Pellowe", "Hugo Pintassilgo", "Elisa Campanário"]),
    ("Cultura material da cena", "", "Telas, luz, figurino e o que restou deles.", "#2ea8e5", ["Thomas Garrowby", "Robert Oxenby", "Nora Fenwright", "Carla Vidigueira", "Irene Valecourt"]),
    ("Antiquários do teatro", "", "As primeiras histórias, feitas de anedotas e de grandes noites.", "#f19837", ["Walter Thornbeck", "Otávio Brejaúva", "Edwin Marlpit", "Desmond Stannick"]),
]

# title, claim, what would bring it down, and its evidence: (for or against, work, words). Those marked are highlights; the others, citations.
HYPOTHESES = [
    ("O relógio entrou pela luz", "O horário fixo chegou aos bastidores com o gás, que se pagava por hora, e não com o regulamento.", "Encontrar horários cobrados com rigor em uma casa iluminada a vela.", [
        ("supports", "quillmoor", "Here the clock came in with the gas"), ("supports", "quillmoor", "Orme decided it badly"), ("contradicts", "restelo", "registra atrasos de dez minutos"),
        ("contradicts", "quillmoor", "Serrado found the same gap"), ("supports", "quillmoor", "Whoever lit the lamps")]),
    ("Descanso era trabalho sem salário", "O que a direção chamava de descanso eram as horas que ela não pagava: o ensaio, a segunda-feira e o verão.", "Contratos que paguem o ensaio, ou verões sem serviço nas oficinas da casa.", [
        ("supports", "restelo", "Descansar era um verbo"), ("supports", "restelo", "Ninguém o chamava de trabalho"), ("supports", "pintassilgo", "às oito da noite"), ("supports", "restelo", "Quem paga o ensaio"), ("contradicts", "restelo", "Ao contrário de Stannick")]),
]

TERMS = {
    "term": {"Ponto (ofício)": "caixa do ponto, livro do ponto, livros de ponto, o ponto, prompter", "Galeria": "galeria, geral, gallery", "Multa": "multa, multas, fine, fines, fined", "Ensaio": "ensaio, ensaiar, rehearsal, rehearse*",
             "Gás e velas": "gás, vela, velas, gas, candle, candles, gaslight", "Descanso": "descanso, descansar, recolher-se, rest"},
    "place": {"Ellerford": "Ellerford", "São Paulo": "São Paulo", "Teatro do Largo": "Teatro do Largo, no Largo, do Largo", "Theatre Royal": "Theatre Royal, the Royal, o Royal, do Royal"},
}

BUNDLE = ("Para o capítulo 2", "O que reler antes de voltar à noite de espetáculo.", [("campanario", "A fila da bilheteria."), ("pellowe", "Conferir a citação da galeria."), ("pintassilgo", "Os borderôs."), ("garrowby", "")])

# What is still to do in the text: title, note, state, and the chapter with how a paragraph of it begins (or only the chapter), with the day it was written.
GOALS = [
    ("Explicar de onde vêm os números da folha", "Dizer que são os de março de 1872.", "todo", "1 A casa", "Em 1872, o Largo tinha 61 pessoas", "2026-10-06"),
    ("Explicar a diferença entre velas e gás", "", "done", "1 A casa", "Falta explicar por que o regulamento", "2026-10-06"),
    ("Não depender só da Gazeta", "Ver se o Espectador de 1872 foi digitalizado.", "todo", "2 A noite", "Os jornais paulistas descreviam", "2026-10-20"),
    ("Achar os salários de verão", "Hipótese 2. Sem eles, a seção fica só com as cartas.", "todo", "3 A estrada", "O ponto não viajava", "2026-11-10"),
    ("Incluir um teatro de variedades", "Fica fora do recorte.", "dropped", "", "", "2026-10-06"),
]

# name, note, what it is about, and its passages: chapter, how the paragraph begins, role, note.
LINES = [
    ("O ponto, do começo ao fim", "Tavares e Cobbold atravessam os três capítulos. O leitor não pode perdê-los no 2.", ("term", "Ponto (ofício)"), [
        ("1 A casa", "Gilda Restelo", "planted", ""), ("1 A casa", "Os salários variavam", "developed", "Apresenta os dois."), ("2 A noite", "O ponto entrava antes", "developed", ""), ("3 A estrada", "O ponto não viajava", "resumed", "")]),
    ("Quem decide a hora", "A introdução pergunta quando se sai. A resposta só vem no último parágrafo.", ("hypothesis", "O relógio entrou pela luz"), [
        ("1 A casa", "O regulamento do Largo é de 1867", "planted", ""), ("2 A noite", "A luz decidia o trabalho", "developed", ""), ("3 A estrada", "Quem acende a luz", "closed", "")]),
]
