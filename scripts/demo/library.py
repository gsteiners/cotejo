"""The invented library: who wrote what, what each one is known for saying, and who cites whom.

All of it is invented: authors, books, publishers, journals, archives and newspapers, and the town of Ellerford. None may have the name of somebody who wrote
about the theatre: look for a new one before adding it. The examples are about the theatre of a city.
"""

from dataclasses import dataclass
from typing import Dict, List, Tuple

NOTICE = {
    "pt": "Obra inventada para a demonstração do Cotejo. Não existem a autoria, os livros citados, os arquivos nem os jornais.",
    "en": "A work invented for the demonstration of Cotejo. Neither the author nor the books, archives and newspapers it cites exist.",
}


@dataclass(frozen=True)
class Work:
    author: str
    title: str
    place: str
    publisher: str  # or the journal
    year: int
    short: str  # as the notes call it after the first time
    language: str
    shelf: str  # the collection it is in
    cites: str  # by their keys, those it cites most first
    says: Tuple[str, str]  # what others quote of it, with no full stop: both are in its text
    kind: str = "book"  # book | article | chapter
    volume: str = ""  # of a journal: volume, number. Of a chapter: the book and who organised it
    system: str = "foot"  # foot | end (of the book, or of the chapter) | year (author and date)

    @property
    def surname(self) -> str:
        return self.author.split()[-1]


SHELVES = {"teatro": ("História do teatro", ""), "trabalho": ("Trabalho e salários", "teatro"), "palco": ("Palco e cenografia", "teatro"), "publico": ("Público", "teatro"),
           "viagem": ("Companhias em viagem", "teatro"), "arquivos": ("Arquivos e fontes", "teatro")}

WORKS: Dict[str, Work] = {
    "restelo": Work(
        "Gilda Restelo", "O ponto e a cena", "São Paulo", "Edições Lampião", 2020, "O ponto", "pt", "trabalho", "",
        ("O ponto é a memória que a plateia não deve ouvir", "Descansar era um verbo que o regulamento não conhecia")),
    "quillmoor": Work(
        "Harriet Quillmoor", "The Prompter's Box: Labour behind the Curtain", "Ellerford", "Bellfounder Press", 2009, "Prompter's Box", "en", "trabalho", "",
        ("The prompter was paid to be forgotten", "Silence was the one skill the house never listed among its wages")),
    "pintassilgo": Work(
        "Hugo Pintassilgo", "Cartazes e bilheterias: o que se vendia à porta do teatro", "Lisboa", "Revista de Estudos da Ribalta", 2007, "Cartazes", "pt", "publico", "",
        ("O cartaz prometia o que o contrato negava", "A bilheteria era o primeiro arquivo da noite"), "article", "9, 2", "year"),
    "larkmoor": Work(
        "Edith Larkmoor", "Wages of Applause", "Ellerford", "Bellfounder Press", 2001, "Wages", "en", "trabalho", "stannick marlpit garrowby pellowe thornbeck valecourt serrado",
        ("Applause was counted every night and labour only once a quarter", "The dark week fell on the wardrobe before it fell on the leading man"), system="end"),
    "stannick": Work(
        "Desmond Stannick", "Comedy by Lamplight", "London", "Merriton", 1974, "Comedy", "en", "palco", "thornbeck marlpit brejauva",
        ("No season was ever saved by its scenery", "A comedy is rehearsed by the audience long before the actors learn it")),
    "garrowby": Work(
        "Thomas Garrowby", "Painted Skies: Scenery and Its Makers", "York", "Northgate", 1986, "Painted Skies", "en", "palco", "stannick oxenby thornbeck marlpit",
        ("Every sky was painted twice, once for the gaslight and once for the ledger", "The painter signed where only a stagehand could read him")),
    "pellowe": Work(
        "Judith Pellowe", "Cheap Seats: The Gallery and Its Noise", "Leeds", "Journal of Playhouse Studies", 1992, "Cheap Seats", "en", "publico", "stannick oxenby thornbeck garrowby marlpit",
        ("The gallery was the only critic who paid to be heard", "Noise was a kind of ownership"), "article", "14, 1"),
    "marlpit": Work(
        "Edwin Marlpit", "Strolling Companies", "London", "Merriton", 1961, "Strolling", "en", "viagem", "thornbeck brejauva",
        ("A company on the road owned nothing that could not be folded", "The inn was the second stage of every tour")),
    "fenwright": Work(
        "Nora Fenwright", "The Wardrobe Account", "Leeds", "Mill Lane", 2013, "Wardrobe", "en", "arquivos", "larkmoor quillmoor valecourt garrowby vidigueira stannick",
        ("A costume account is a diary kept in thread", "The wardrobe kept its own calendar"), "chapter", "Papers of the Playhouse, Clara Dunmarrow", "year"),
    "oxenby": Work(
        "Robert Oxenby", "Gas and Candle", "York", "Northgate", 1979, "Gas and Candle", "en", "palco", "stannick thornbeck marlpit",
        ("Whoever lit the lamps decided when the evening began", "Light was the first servant of the house and the first to be dismissed")),
    "serrado": Work(
        "Ana Serrado", "Maestros do palco", "Rio de Janeiro", "Editora do Largo", 1998, "Maestros do palco", "pt", "trabalho", "stannick marlpit brejauva pellowe oxenby",
        ("O maestro regia a orquestra, e o relógio regia o maestro", "Quem paga o ensaio manda no espetáculo")),
    "louzeiro": Work(
        "Bento Louzeiro", "Teatros e ofícios", "São Paulo", "Edições Lampião", 2005, "Teatros e ofícios", "pt", "trabalho", "serrado larkmoor stannick moscoso brejauva garrowby",
        ("O ofício do palco se aprendia no escuro", "Nenhum cartaz trazia o nome de quem erguia o pano")),
    "vidigueira": Work(
        "Carla Vidigueira", "Arquivos do camarim", "Lisboa", "Ribalta", 2011, "Arquivos do camarim", "pt", "arquivos", "serrado louzeiro larkmoor pintassilgo moscoso quillmoor",
        ("O camarim guardou o que a direção mandou jogar fora", "Um arquivo de teatro é feito de dívidas")),
    "campanario": Work(
        "Elisa Campanário", "A noite da estreia", "Rio de Janeiro", "Editora do Largo", 2014, "A noite da estreia", "pt", "publico", "pellowe pintassilgo serrado stannick vidigueira",
        ("A estreia começava na fila da bilheteria", "O público da galeria conhecia o texto melhor do que a crítica")),
    "mourisco": Work(
        "Fábio Mourisco", "Companhias em viagem", "Porto", "Ribalta", 2018, "Companhias em viagem", "pt", "viagem", "marlpit louzeiro quillmoor serrado campanario fenwright",
        ("A companhia em viagem era uma casa sem paredes", "Cada cidade cobrava da companhia um preço diferente pelo mesmo aplauso")),
    "moscoso": Work(
        "Iara Moscoso", "Ensaio geral: disciplina e descanso", "Porto", "Ribalta", 2003, "Ensaio geral", "pt", "trabalho", "serrado larkmoor stannick brejauva marlpit",
        ("O ensaio geral era o único dia em que todos trabalhavam de graça", "A multa ensinava mais depressa do que o ensaio"), "chapter", "O teatro por dentro, Lúcia Fontanário", "end"),
}

# Cited, and not in the library.
ABSENT: Dict[str, Work] = {
    "thornbeck": Work("Walter Thornbeck", "A History of the Playhouse", "London", "Merriton", 1938, "Playhouse", "en", "", "", ("", "")),
    "valecourt": Work("Irene Valecourt", "Seamstresses of the Opera", "Leeds", "Mill Lane", 1997, "Seamstresses", "en", "", "", ("", "")),
    "brejauva": Work("Otávio Brejaúva", "Crônicas do Largo", "São Paulo", "Tipografia da Ribalta", 1911, "Crônicas", "pt", "", "", ("", "")),
}
EVERY = {**WORKS, **ABSENT}

# The sources, the same in many works. {n} is a box, {d} a day and {y} a year.
SOURCES = {
    "pt": [
        "Arquivo do Teatro do Largo, Livros de contas, cx. {n}",
        "Arquivo do Teatro do Largo, Contratos, cx. {n}",
        "*Gazeta da Ribalta*, São Paulo, {d} maio {y}, p. 2",
        "*O Espectador do Largo*, São Paulo, {d} jun. {y}, p. 3",
        "Ellerford Record Office, Theatre Royal Papers, box {n}",
    ],
    "en": [
        "Theatre Royal Papers, box {n}, Ellerford Record Office",
        "Wardrobe Accounts, box {n}, Ellerford Record Office",
        "*The Evening Playgoer*, {d} March {y}",
        "*Ellerford Courier*, {d} June {y}",
        "Arquivo do Teatro do Largo, Livros de contas, cx. {n}",
    ],
}

# What the works that nobody will read from end to end are made of: by language and subject. Each uses a sentence once.
SENTENCES: Dict[str, Dict[str, List[str]]] = {
    "pt": {
        "trabalho": [
            "Os carpinteiros recebiam por semana, e os músicos, por noite.", "O salário da costureira saía da mesma gaveta que o dinheiro das velas.", "Ninguém nos bastidores era pago pelo ensaio.",
            "A folha de pagamento tinha duas colunas, a dos nomes e a dos apelidos.", "Quem faltava por doença perdia o dia e ainda devia a multa.", "O contrato durava uma temporada, e a dívida, às vezes, duas.",
            "As horas da montagem não aparecem em nenhuma conta.", "O regulamento de 1867 fixou a entrada às oito e não fixou a saída.", "Os adiantamentos prendiam mais do que os contratos.",
            "No verão, com a casa fechada, metade do pessoal procurava serviço nas oficinas do bairro.", "A gratificação de Natal era um favor e constava como despesa.", "Os bilheteiros contavam o dinheiro em pé.",
        ],
        "palco": [
            "O cenário de um bosque servia a seis peças e a três companhias.", "A tela velha voltava à oficina e era raspada até a trama.", "O gás exigia um homem só para ele.", "As coxias eram estreitas, e o piso, gasto nos mesmos lugares.",
            "Trocar o telão levava quatro minutos e seis pessoas.", "O pintor cobrava pelo metro e reclamava da cola.", "A cortina subia torta desde a reforma de 1874.",
        ],
        "publico": [
            "A galeria chegava cedo e comia ali mesmo.", "O preço do camarote não mudou em vinte anos, e o da geral mudou sete vezes.", "Assobiar tinha regras que todos conheciam.", "Nas noites de chuva, a casa abria mais tarde.",
            "Os jornais descreviam a plateia antes de descrever a peça.", "Quem comprava fiado sentava atrás da coluna.", "O intervalo durava o tempo de uma conversa de negócios.",
        ],
        "viagem": [
            "A bagagem ia um dia antes, com os carpinteiros.", "Cada cidade pedia uma peça que já conhecia.", "O empresário pagava a pensão e descontava do salário.", "Nas vilas, o palco era montado no salão da câmara.",
            "A companhia voltava menor do que tinha saído.", "Uma estrada ruim custava mais do que uma crítica ruim.",
        ],
        "arquivos": [
            "Os livros de contas registram as velas antes de registrar o coro.", "Faltam os cadernos de duas temporadas, justamente as de prejuízo.", "As cartas foram guardadas por uma camareira, e não pela direção.",
            "O inventário de 1881 conta os chapéus e esquece as pessoas.", "A letra muda no meio do livro, e com ela muda o que se anota.", "O que se perdeu no incêndio foi sobretudo o que era repetido.",
        ],
    },
    "en": {
        "trabalho": [
            "Carpenters were paid by the week and musicians by the night.", "The seamstress drew her wages from the same drawer as the candle money.", "Nobody in the wings was paid for a rehearsal.",
            "The pay list had two columns, one for names and one for nicknames.", "Those who were ill lost the day and still owed the fine.", "A contract lasted one season, and a debt sometimes two.",
            "The hours spent putting up the set are in no account.", "The rules of 1866 fixed the hour of arrival and not that of leaving.", "Advances held people better than contracts did.",
            "In the summer, with the house closed, half of the staff looked for work in the shops nearby.", "The Christmas gift was a favour, and was entered as an expense.", "The box office counted its money standing up.",
        ],
        "palco": [
            "One painted forest served six plays and three companies.", "Old canvas went back to the shop and was scraped to the thread.", "Gas needed a man of its own.", "The wings were narrow, and the boards were worn in the same places.",
            "Changing the backcloth took four minutes and six people.", "The painter charged by the yard and complained about the glue.", "The curtain had risen crooked since the repairs of 1873.",
        ],
        "publico": [
            "The gallery came early and ate where it sat.", "The price of a box did not change in twenty years, and that of a bench changed seven times.", "Whistling had rules that everybody knew.", "On wet evenings the doors opened late.",
            "The papers described the house before they described the play.", "Those who bought on credit sat behind the pillar.", "The interval lasted as long as a conversation about business.",
        ],
        "viagem": [
            "The baggage went a day ahead, with the carpenters.", "Every town asked for a play it knew already.", "The manager paid for the lodgings and took it out of the wages.", "In the villages the stage was put up in the corn hall.",
            "The company came home smaller than it had left.", "A bad road cost more than a bad review.",
        ],
        "arquivos": [
            "The ledgers list the candles before they list the chorus.", "The books of two seasons are missing, and they are those that lost money.", "The letters were kept by a dresser and not by the management.",
            "The inventory of 1880 counts the hats and forgets the people.", "The handwriting changes halfway through the book, and with it what is written down.", "What the fire took was above all what had been copied twice.",
        ],
    },
}

# The sentences that cite, with {n} for the author. What they say before the name gives the citation its tone.
LEADS = {
    "pt": [
        "Como mostrou {n}, a conta da casa não batia com a conta de quem trabalhava nela.", "Ao contrário de {n}, não encontrei sinal de um acordo entre a direção e as oficinas.", "{n} descreve a mesma noite a partir da plateia.",
        "Sobre a contratação por temporada, a referência continua a ser o livro de {n}.", "Segundo {n}, a regra valia para todos e era cobrada de poucos.", "É preciso discordar de {n} neste ponto: a multa não era exceção.",
        "Em comparação com o quadro de {n}, a temporada paulista parece curta.", "{n} já tinha contado as mãos que cada cena exigia.",
    ],
    "en": [
        "As {n} has shown, the accounts of the house and those of its workers never agreed.", "Contrary to {n}, I found no trace of an agreement between the management and the shops.", "{n} describes the same evening from the other side of the curtain.",
        "On hiring by the season, the work to read is still that of {n}.", "The argument here follows {n}, with one reservation.", "{n} overlooked the fines, which were no exception.",
        "Compared with the picture drawn by {n}, the season in Ellerford looks short.", "It was {n} who first counted the hands behind each scene.",
    ],
}
QUOTED = {
    "pt": ["“{q}”, escreveu {n}, e os livros de contas confirmam.", "{n} resumiu o problema em uma frase: “{q}”.", "“{q}”, na fórmula de {n}."],
    "en": ["“{q},” wrote {n}, and the account books agree.", "{n} put the matter in a sentence: “{q}.”", "“{q},” in the words of {n}."],
}
HEADINGS = {
    "pt": {"trabalho": ["A folha de pagamento", "Horas sem nome", "O acordo e a multa"], "palco": ["A oficina", "Luz e tela", "O que não se vê"], "publico": ["À porta", "A galeria", "O dia seguinte"],
           "viagem": ["A partida", "Pensões e salões", "A volta"], "arquivos": ["O que ficou", "Cadernos e recibos", "Lacunas"]},
    "en": {"trabalho": ["The Pay List", "Hours without a Name", "Bargains and Fines"], "palco": ["The Paint Room", "Light and Canvas", "Out of Sight"], "publico": ["At the Door", "The Gallery", "The Next Morning"],
           "viagem": ["Setting Out", "Inns and Halls", "Coming Home"], "arquivos": ["What Was Kept", "Books and Receipts", "Gaps"]},
}
