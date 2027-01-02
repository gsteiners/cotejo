import { useShared } from '../App';
import { Picture, PictureName } from '../icons';
import { tr } from '../lang';
import { Area } from '../route';
import { Dialog } from '../ui';

/** Keys pressed together are joined by ` + `, those that do the same, or the opposite, by ` | `, and the ends of a row of them by ` a `. */
type Shortcut = [keys: string, does: string];

/** Every shortcut of the program, by where it works: without `areas`, in all. A new one, or one that changes, must be written here too. */
const SHORTCUTS: { title: string; areas?: Area[]; items: Shortcut[] }[] = [
  {
    title: tr`Em todo o programa`,
    items: [
      ['?', tr`Abre esta janela`],
      ['Ctrl + K', tr`Busca na Biblioteca. Na janela separada dos códigos, procura um código`],
      ['Esc', tr`Fecha a janela aberta`],
    ],
  },
  {
    title: tr`Biblioteca`,
    areas: ['biblioteca'],
    items: [
      ['↓ | ↑', tr`Na busca, vão do campo aos resultados e de um a outro`],
      [tr`Clique`, tr`Mostra os detalhes da obra`],
      [tr`Dois cliques`, tr`Abrem a obra no Leitor`],
      [tr`Ctrl + clique`, tr`Marca ou desmarca a obra, para agir em várias de uma vez`],
      [tr`Shift + clique`, tr`Marca todas, da última clicada até esta`],
      [tr`Botão do meio`, tr`Abre a obra em outra aba`],
    ],
  },
  {
    title: tr`Conferir o texto refeito de um PDF`,
    areas: ['biblioteca'],
    items: [
      ['J | K', tr`Nas dúvidas, a seguinte ou a anterior`],
      ['1', tr`A palavra está certa como ficou`],
      [tr`2 e 3`, tr`Troca pelo que outro leitor viu, na ordem dos botões`],
      ['0', tr`Não é texto: sai da cópia`],
      ['E', tr`Escreve o que está impresso. Enter troca, e Esc desiste`],
      [tr`Shift + clique`, tr`Em Página, escolhe várias palavras seguidas`],
    ],
  },
  {
    title: tr`Leitor: ler e navegar`,
    areas: ['leitor'],
    items: [
      ['Ctrl + F', tr`Busca no texto da obra`],
      ['Enter | Shift + Enter', tr`Na busca, resultado seguinte ou anterior`],
      ['F3 | Shift + F3', tr`Trecho seguinte ou anterior dos que a busca da Biblioteca achou`],
      ['Alt + ← | Alt + →', tr`Volta ao ponto de onde você saltou, pelo sumário, pelas miniaturas, pela busca ou por uma nota, e avança de novo`],
      ['P', tr`Mostra ou recolhe as miniaturas das páginas de um PDF`],
      ['← | → | ↑ | ↓', tr`Nas miniaturas, vão à página ao lado ou à de cima ou de baixo. Home e End, à primeira e à última`],
      ['J | K', tr`Citação ou destaque seguinte ou anterior`],
      ['Esc', tr`Solta o que está selecionado e volta à lista`],
      [tr`Clique`, tr`Fora do que está selecionado, faz o mesmo que Esc`],
      ['Ctrl + Z', tr`Desfaz a última mudança em citações ou destaques`],
      ['Ctrl + Shift + Z | Ctrl + Y', tr`Refaz o que você desfez, enquanto não houver outra mudança na obra`],
      ['Ctrl + + | Ctrl + -', tr`Aumenta ou diminui a página`],
      [tr`Ctrl + roda do mouse`, tr`O mesmo, no ponto em que está o mouse`],
      ['Ctrl + 0', tr`Volta a 100%`],
      [tr`Mouse parado`, tr`No número de uma nota, mostra o texto dela e o que ela cita. O clique vai até a nota`],
      [tr`Clique`, tr`No texto de uma nota, mostra o que ela cita e as alças para corrigir onde ela começa e acaba. Onde há também um destaque, o primeiro clique é dele, e o seguinte, da nota`],
      [tr`Dois cliques`, tr`No texto de uma nota, vão ao trecho em que ela é chamada. Num destaque, só depois de a nota estar escolhida`],
      [tr`Clique`, tr`Em uma figura de EPUB, mostra só ela, em tela cheia. Ali, + e -, ou Ctrl e a roda do mouse, mudam o tamanho, e arrastar a move`],
      ['I', tr`Recorta uma área de uma página de PDF: um mapa, uma tabela, uma gravura. Arraste para desenhar o retângulo, e Esc desiste`],
      [tr`Dois cliques`, tr`Na linha entre dois painéis, voltam ao tamanho padrão`],
    ],
  },
  {
    title: tr`Leitor: com um trecho do texto selecionado`,
    areas: ['leitor'],
    items: [
      ['H | U', tr`Destaca ou sublinha, com a última cor usada`],
      [tr`1 a 8`, tr`Destaca com uma das oito cores, na ordem em que aparecem`],
      ['E', tr`Destaca e escolhe um código`],
      ['R', tr`Destaca e aplica o último código usado`],
      ['Ctrl + C', tr`Copia o texto`],
      ['T', tr`Traduz, com o tradutor escolhido nas configurações, ou fecha a tradução`],
      ['C', tr`Destaca com a última cor e escreve o comentário, ao lado do trecho`],
      ['O', tr`Em um PDF escaneado, corrige o texto que o programa lê nestas palavras. Enter guarda, e Esc desiste`],
      ['Q', tr`Destaca com a última cor e copia como cartão, para colar no Excalidraw`],
      ['N', tr`Destaca com a última cor e leva o trecho para a nota de leitura`],
      ['S', tr`Destaca com a última cor e marca como essencial`],
    ],
  },
  {
    title: tr`Leitor: com um destaque aberto`,
    areas: ['leitor'],
    items: [
      ['E', tr`Aplica ou tira um código. Na lista, vale para todos os marcados`],
      ['R', tr`Aplica o último código usado`],
      [tr`1 a 8`, tr`Muda a cor`],
      ['H | U', tr`Muda para destaque ou para sublinhado`],
      ['C', tr`Escreve o comentário, ao lado do trecho`],
      ['Ctrl + Enter | Esc', tr`Termina o comentário`],
      ['Q', tr`Copia como cartão, para colar no Excalidraw. Na lista, vale para todos os marcados`],
      ['N', tr`Leva o trecho para a nota de leitura, onde está o cursor dela`],
      ['S', tr`Marca como essencial, ou tira a marca. Na lista, vale para todos os marcados`],
      ['G', tr`Junta com o destaque seguinte`],
      ['X', tr`Exclui o destaque. Na lista, todos os marcados`],
      [tr`Shift + clique`, tr`Nas caixas da lista, marca todos até ali`],
    ],
  },
  {
    title: tr`Leitor: rever os destaques antigos`,
    areas: ['leitor'],
    items: [
      ['M', tr`Mantém o destaque como está e, na revisão em sequência, traz o próximo. Na lista, vale para todos os marcados`],
      ['E | S | X', tr`Na revisão em sequência, codificar, marcar como essencial ou excluir também trazem o próximo`],
      ['Shift + S', tr`Marca como essencial sem passar ao próximo, para também codificar ou comentar`],
      ['J | K', tr`Passa ao próximo ou ao anterior, e deixa este para depois`],
    ],
  },
  {
    title: tr`Leitor: na nota de leitura`,
    areas: ['leitor'],
    items: [
      ['N', tr`Sem nada selecionado, abre a nota para continuar a escrever`],
      ['Ctrl + B | Ctrl + I', tr`Negrito ou itálico`],
      ['Ctrl + Z | Ctrl + Shift + Z', tr`Desfaz ou refaz o que foi escrito na nota`],
      ['Tab | Shift + Tab', tr`Em uma lista, põe o item dentro do anterior ou o tira`],
      [tr`Clique`, tr`No link de um trecho, vai até ele na página`],
      [tr`Ctrl + clique`, tr`Abre qualquer outro link`],
      ['Esc', tr`Sai do texto, e as teclas do Leitor voltam a valer`],
    ],
  },
  {
    title: tr`Leitor: com o quadro aberto`,
    areas: ['leitor'],
    items: [
      ['Q', tr`Põe no quadro, como cartão, o destaque ou a citação que estiver aberta, os marcados na lista ou o trecho selecionado, que antes é destacado`],
      [tr`Arrastar`, tr`Leva para o quadro o destaque aberto ou o trecho da citação aberta, na página, ou um destaque ou uma citação da lista. Um dos marcados leva todos`],
      [tr`Shift + arrastar`, tr`Na página, seleciona o texto dentro do que está aberto, em vez de levá-lo para o quadro`],
      [tr`Clique`, tr`Em um cartão, leva a página até o trecho dele, também em outra obra`],
      ['Ctrl + S', tr`Salva o quadro no cofre do Obsidian`],
      ['Ctrl + Z | Ctrl + Shift + Z', tr`Com o quadro em uso, desfaz ou refaz o que foi feito nele`],
    ],
  },
  {
    title: tr`Leitor: conferir as citações`,
    areas: ['leitor'],
    items: [
      ['C', tr`Confirma a citação`],
      ['E', tr`Corrige a citação. Numa nota sem citação, cria uma`],
      ['X', tr`Não é citação. Numa nota sem citação, diz que é só comentário`],
      ['Q', tr`Copia a citação como cartão, para colar no Excalidraw`],
      ['A', tr`Aceita a sugestão da IA`],
      ['A | X', tr`Na citação que só a IA viu, cria ou descarta`],
    ],
  },
  {
    title: tr`Códigos`,
    areas: ['codigos'],
    items: [
      [tr`Ctrl + clique`, tr`Soma o código à seleção, ou o tira dela`],
      [tr`Clique`, tr`Em “Concentrados em uma obra”, embaixo da busca, deixa na árvore só os códigos com cinco trechos ou mais em que uma só obra tem 60% ou mais`],
      [tr`Arrastar`, tr`Leva o código, ou todos os marcados se ele é um deles, para dentro de outro ou para o primeiro nível. Em Juntar, que aparece no outro código, viram um só. Sobre um destaque, também no Leitor de outra janela, são aplicados a ele`],
      [tr`Shift + clique`, tr`Na janela separada, no botão +: na codificação em sequência, aplica sem passar ao destaque seguinte`],
      ['Ctrl + Z | Ctrl + Shift + Z', tr`Na janela separada, desfaz ou refaz o último código aplicado dali`],
    ],
  },
  {
    title: tr`Aplicar códigos no Leitor`,
    areas: ['leitor', 'codigos'],
    items: [
      ['Ctrl + Shift + E', tr`Escolhe um código, mesmo enquanto você escreve um comentário`],
      ['Ctrl + Shift + D', tr`Aplica o último código usado`],
      [tr`Ctrl + Shift + 1 a 9`, tr`Aplica um dos códigos fixados`],
      ['↑ | ↓', tr`Na lista de códigos, anda entre eles`],
      ['Enter', tr`Aplica o código escolhido, ou o tira se já estava aplicado`],
      ['Shift + Enter', tr`Aplica e continua na lista, para aplicar outro`],
    ],
  },
  {
    title: tr`Mapas e Dissertação`,
    areas: ['mapas', 'dissertacao'],
    items: [
      [tr`Clique`, tr`Em uma citação do painel, abre o livro no ponto em que ela está. Na janela separada, usa o Leitor que já estiver aberto ou a janela de onde ela foi aberta`],
      ['Esc', tr`Solta o que está escolhido e fecha o painel dos trechos`],
      ['Tab | Enter', tr`Anda pelos itens do desenho e escolhe um`],
      ['Enter', tr`Na busca da Rede do acervo, escolhe a primeira obra encontrada`],
      ['▸', tr`Na matriz das Fontes primárias, abre os fundos e as séries de um arquivo. O número é o de citações, e a cor, a parte que elas são das fontes da coluna`],
      ['☐', tr`Em Citados juntos, marca os autores do par, para criar uma corrente com eles ou pô-los em uma que já existe. No desenho, clique no círculo de um autor para marcar só ele`],
      ['9×', tr`Em Quem cita quem, um clique no que está embaixo de um nome (“cita de volta 9×”) mostra as citações no sentido inverso, e um botão volta. Quem não tem obra lida no acervo não tem nada ali: não se sabe se cita`],
      [tr`É a mesma pessoa…`, tr`Em Quem cita quem e na página do autor, junta dois nomes que são da mesma pessoa, depois de mostrar as obras de cada um. Separar desfaz`],
      ['○', tr`Em Dissertação inteira, a pessoa só está em nota ou citação naquele capítulo. O filtro Só nas notas e citações mostra os autores que o texto nunca nomeia`],
      [tr`Dispensar o aviso`, tr`Em Dissertação inteira, no painel de quem é apresentado duas vezes: as duas passagens ficam lado a lado, e a pessoa sai do filtro Apresentadas duas vezes. Avisar de novo desfaz`],
      [tr`Equilíbrio`, tr`Em Em que se apoia, abre cada capítulo em seções e mostra quantas citações são de fontes, de que décadas são as obras e quanto do texto é citação direta. Em laranja, o que passa dos limites escritos ali. Cada número abre o que foi contado`],
      [tr`Fontes`, tr`Em Em que se apoia, compara as fontes dos capítulos com as das obras lidas: as que só a dissertação cita, com os nomes parecidos para conferir, as que estão nos dois lados, até que nível coincidem, e as que só as obras citam. Cada uma abre os trechos dos dois lados`],
      [tr`Através de quem`, tr`Em Dissertação inteira, no painel de um termo ou lugar: as pessoas, as obras e as fontes que estão nos mesmos parágrafos, também nas notas deles, e em quantos cada uma aparece ao todo. Com cinco parágrafos ou mais, diz quem está em mais deles e em que capítulos falta. Cada uma abre os parágrafos em comum`],
      [tr`Partitura`, tr`Em Dissertação inteira, uma linha para cada pessoa, termo, lugar, fonte ou obra, da primeira seção em que está à última. Mostra o que atravessa a dissertação, o que some e volta e o que fica em um capítulo só. Cada marca abre os trechos, com a bandeira para criar uma meta`],
      [tr`Guardar retrato`, tr`Em Dissertação inteira e Em que se apoia, guarda quantas vezes cada coisa aparece em cada capítulo, para comparar depois. O programa também guarda um por semana, se algo mudou: estão em Retratos, e dar nome a um deles o passa para os seus`],
      [tr`A escrita ao longo do tempo`, tr`Em Retratos, um ponto para cada retrato e um para agora: as palavras, as citações por mil palavras, ou as fontes e a bibliografia. O losango é o que você guardou, e o ponto pequeno, o automático. Um clique compara com ele`],
      [tr`Metas de revisão`, tr`A bandeira anota o que falta fazer no texto: está ao lado do que as telas da Escrita apontam, e as metas ficam em Metas de revisão. Uma meta presa a um trecho vai com ele quando os parágrafos mudam de ordem ou o arquivo muda de nome. Se o trecho mudou, ela continua lá e mostra o mais parecido, para você confirmar ou escolher outro`],
      [tr`Fios condutores`, tr`Em Dissertação, uma linha para cada ideia que atravessa o texto, com os trechos que a plantam, desenvolvem, retomam e fecham, ligados por arcos. Em laranja, as pontas soltas: o que nenhum capítulo seguinte retoma nem fecha. Sugerir papéis com IA mostra antes o que vai e para quem, e o que vem só vale depois que você confirma`],
      ['3 → 13', tr`Em Dissertação inteira, com um retrato em Comparar com: quantas vezes aparecia e quantas aparece. “–” é o que o retrato não contou, e não o que não havia`],
      [tr`Roda do mouse`, tr`Em Quem cita quem, aproxima ou afasta. Arrastar move o desenho`],
    ],
  },
];

/** What the pictures of the buttons are, in the words that the buttons themselves say. A new one in these screens must be written here too. */
const LEGEND: { title: string; areas: Area[]; items: [PictureName, string][] }[] = [
  {
    title: tr`Barra do Leitor`,
    areas: ['leitor'],
    items: [
      ['contents', tr`Sumário`], ['pages', tr`Páginas`], ['back', tr`Voltar`], ['fit', tr`Ajustar à largura`], ['comments', tr`Comentários`], ['crop', tr`Recortar`], ['board', tr`Quadro`], ['undo', tr`Desfazer`], ['redo', tr`Refazer`],
      ['done', tr`Fechar a obra`], ['codesWindow', tr`Códigos em janela`], ['panel', tr`Painel`],
    ],
  },
  {
    title: tr`Abas do Painel`,
    areas: ['leitor'],
    items: [['quotes', tr`Citações`], ['spark', tr`Só a IA viu`], ['bare', tr`Notas sem citação`], ['marker', tr`Meus destaques`], ['note', tr`Notas`]],
  },
  {
    title: tr`Trechos e destaques`,
    areas: ['leitor'],
    items: [
      ['code', tr`Codificar`], ['underline', tr`Sublinhar`], ['comment', tr`Comentar`], ['star', tr`Marcar como essencial`], ['keep', tr`Manter assim`], ['later', tr`Pôr a rever`], ['again', tr`Repetir o último código`],
      ['note', tr`Levar para a nota`], ['reference', tr`Copiar com referência`], ['card', tr`Copiar como cartão`], ['board', tr`Pôr no quadro`], ['link', tr`Copiar link`], ['translate', tr`Traduzir`], ['cite', tr`Nova citação`],
      ['show', tr`Ver na página`], ['figure', tr`Ajustar a figura`], ['join', tr`Juntar`], ['all', tr`Marcar todos`], ['zotero', tr`Abrir no Zotero`], ['obsidian', tr`Nota no Obsidian…`], ['trash', tr`Excluir`],
    ],
  },
  {
    title: tr`Citações`,
    areas: ['leitor'],
    items: [['pencil', tr`Corrigir`], ['split', tr`Dividir`], ['join', tr`Juntar`], ['map', tr`Ver no mapa`], ['book', tr`Ver a obra citada`], ['beside', tr`Abrir obra na divisão`]],
  },
  { title: tr`Biblioteca`, areas: ['biblioteca'], items: [['star', tr`Favoritar`], ['map', tr`Ver no mapa`], ['zotero', tr`Mostrar no Zotero`], ['obsidian', tr`Nota no Obsidian…`]] },
  { title: tr`Códigos`, areas: ['codigos'], items: [['undo', tr`Desfazer`], ['redo', tr`Refazer`], ['codesWindow', tr`Janela separada`], ['card', tr`Copiar como cartão`]] },
  { title: tr`Mapas e Dissertação`, areas: ['mapas', 'dissertacao'], items: [['window', tr`Janela separada`], ['join', tr`É a mesma pessoa…`], ['goal', tr`Criar meta`]] },
  { title: tr`Em todo o programa`, areas: ['biblioteca', 'leitor', 'codigos', 'mapas', 'dissertacao'], items: [['bring', tr`Importar`], ['settings', tr`Configurações`], ['power', tr`Encerrar o Cotejo`], ['close', tr`Fechar`]] },
];

const Keys = ({ keys }: { keys: string }) => (
  <>
    {keys.split(/( \| )/).map((one, i) => (i % 2 ? <span key={i} className="text-muted"> / </span> : (
      <span key={i} className="whitespace-nowrap">
        {one.split(/( \+ | a | to )/).map((k, j) => (j % 2 ? <span key={j} className="text-muted">{k}</span> : <kbd key={j}>{k}</kbd>))}
      </span>
    )))}
  </>
);

/** What the pictures of this screen are, and the shortcuts of the program; those of the screen that is open come first. */
export function HelpDialog({ area, onClose }: { area: Area; onClose: () => void }) {
  const { program } = useShared();
  const here = SHORTCUTS.filter((g) => g.areas?.includes(area)).concat(SHORTCUTS.filter((g) => !g.areas));
  const others = SHORTCUTS.filter((g) => !here.includes(g));
  const list = (groups: typeof SHORTCUTS) => (
    <div className="md:columns-2 gap-8">
      {groups.map((g) => (
        <section key={g.title} className="break-inside-avoid pb-5">
          <h4 className="font-semibold mb-1">{g.title}</h4>
          <dl>
            {g.items.map(([keys, does]) => (
              <div key={keys + does} className="grid grid-cols-[9.5rem_minmax(0,1fr)] gap-3 py-1.5 border-t border-line text-xs">
                <dt className="leading-6"><Keys keys={keys} /></dt>
                <dd className="self-center">{does}</dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
    </div>
  );
  return (
    <Dialog title={tr`Ícones e atalhos`} onClose={onClose} wide>
      <h3 className="text-xs text-accent mb-2">{tr`Os ícones desta tela`}</h3>
      {LEGEND.filter((g) => g.areas.includes(area)).map((g) => (
        <section key={g.title} className="pb-4">
          <h4 className="font-semibold mb-1.5">{g.title}</h4>
          <ul className="grid grid-cols-2 md:grid-cols-4 gap-x-4 gap-y-2 text-xs">
            {g.items.filter(([p]) => p !== 'power' || program?.closable).map(([picture, name]) => <li key={picture} className="flex items-center gap-2"><Picture name={picture} />{name}</li>)}
          </ul>
        </section>
      ))}
      <p className="text-xs text-muted mb-5">{tr`O mouse parado sobre um botão diz o nome dele, o que faz e a tecla que faz o mesmo.`}</p>
      <h3 className="text-xs text-accent mb-2">{tr`Atalhos desta tela`}</h3>
      {list(here)}
      <h3 className="text-xs text-accent mb-2">{tr`Atalhos do resto do programa`}</h3>
      {list(others)}
      <p className="text-xs text-muted">{tr`As teclas de uma letra só não valem enquanto você escreve em um campo.`}</p>
    </Dialog>
  );
}
