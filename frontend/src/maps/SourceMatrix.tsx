import { ReactNode, useMemo, useState } from 'react';
import { api } from '../api';
import { Row } from '../csv';
import { tr } from '../lang';
import { href, LINKS } from '../route';
import { MatrixBy, SourceMatrix as Matrix, SourceRow } from '../types';
import { Empty, Loading, Tabs, useData } from '../ui';
import { BY, FILTER, percent } from './CodeMatrix';
import { Cell, Heat, useChosen } from './Heat';
import { Checked, cut, ExportCsv, fullWork, LEVELS, Passages, scopeKey, shortWork, times, useEscape, useMap, useScope, WithPanel } from './shared';

const ofSources = (n: number) => times(n, tr`citação de fontes`, tr`citações de fontes`);
const inWorks = (n: number) => times(n, tr`obra`, tr`obras`);
/** The kinds whose names say by themselves what they are. `Justiça` does not say that it is the reports of a ministry. */
const PLAIN = ['arquivos e colecoes', 'jornais e revistas'];

/** The rows that each is inside of, from the first down. */
function insideOf(rows: SourceRow[]) {
  const above = new Map<string, SourceRow[]>();
  const way: SourceRow[] = [];
  for (const r of rows) {
    way.length = r.depth;
    above.set(r.key, [...way]);
    way.push(r);
  }
  return above;
}

/** Which archives, funds and newspapers each work, collection or current uses. */
export function SourceMatrix({ views }: { views: ReactNode }) {
  const scope = useScope();
  const { params, change } = useMap();
  const by = (params.get('por') ?? 'work') as MatrixBy;
  const single = !!params.get('todas');
  const { data, error } = useData(() => api.sourceMatrix(scope, by, single).then((d) => ({ ...d, by, single })), [scopeKey(scope), by, single]);
  const all = () => change({ todas: 1, s: null });
  return (
    <>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 mb-3">
        {views}
        <Tabs value={by} options={BY} onChange={(por) => change({ por: por === 'work' ? null : por, s: null })} />
        <Tabs value={single ? 'todas' : ''} options={{ '': tr`Em duas obras ou mais${data && ` ${data.shared}`}`, todas: tr`Todas as fontes${data && ` ${data.total}`}` }} onChange={(todas) => change({ todas: todas ? 1 : null, s: null })} />
      </div>
      {!data ? <Loading error={error} /> : !data.citations ? <Empty title={tr`Nenhuma fonte primária`}>{tr`As obras com esses filtros não citam documentos de arquivo, jornais, relatórios ou leis.`}</Empty> : (
        <>
          <Basis data={data} by={data.by} all={data.single ? data.total : data.shared} />
          {data.by !== 'work' && data.columns.every((c) => !c.key) && !scope[data.by] ? (
            data.by === 'current' ? <Empty title={tr`Nenhuma corrente com obras que citam fontes`}>{tr`Ponha os autores em`} <a className="link" href={href('mapas', 'correntes')}>{tr`correntes`}</a> {tr`para comparar as fontes que cada uma usa.`}</Empty>
              : <Empty title={tr`Nenhuma coleção com obras que citam fontes`}><a className="link" href={href('biblioteca', 'zotero')}>{tr`Sincronize com o Zotero`}</a> {tr`para trazer as coleções.`}</Empty>
          ) : !data.rows.length ? (
            data.total ? <Empty title={tr`Nenhuma fonte em duas obras ou mais`}><button className="btn" onClick={all}>{tr`Ver todas as fontes`}</button></Empty>
              : <Empty title={tr`Nenhuma fonte com nome`}>{tr`As notas destas obras não dizem de que arquivo, jornal ou órgão são as fontes. A Árvore mostra o que elas dizem.`}</Empty>
          ) : <Table data={data} by={data.by} />}
        </>
      )}
    </>
  );
}

/** What the table rests on, and what is not in it: said over it, where what is chosen does not hide it. */
function Basis({ data, by, all }: { data: Matrix; by: MatrixBy; all: number }) {
  const none = data.columns.find((c) => !c.key);
  const top = data.rows.filter((r) => !r.depth).length;
  return (
    <div className="text-xs text-muted mb-3 max-w-5xl space-y-1">
      <p>{tr`Citam fontes primárias ${data.works.length} das ${inWorks(data.read)} com citações lidas, em ${times(data.citations)}.`}{data.vague > 0 && <> <strong className="font-medium text-ink">{data.vague === 1 ? tr`Uma ficou fora da tabela` : tr`${data.vague} ficaram fora da tabela`}</strong>{tr`, porque a nota não dá nome ao arquivo, ao jornal ou ao órgão (“Sem arquivo indicado”, “Outros”, “The Papers”).`}</>}</p>
      {by === 'collection' && data.level && data.columns.some((c) => c.key) && <p>{tr`As colunas são as coleções dentro de “${data.level}”, o nível que melhor separa estas obras.`}</p>}
      {by === 'current' && <p>{tr`Na coluna de uma corrente só contam as obras escritas por quem está nela.`} {none && <strong className="font-medium text-ink">{tr`${none.works.length} das ${inWorks(data.works.length)} que citam fontes ${none.works.length === 1 ? tr`fica` : tr`ficam`} em “${none.label}”.`}</strong>}</p>}
      {top < all && <p>{tr`Aparecem as ${top} fontes que estão em mais obras, de ${all}.`}{LINKS && tr` O CSV traz todas.`}</p>}
    </div>
  );
}

function Table({ data, by }: { data: Matrix & { single: boolean }; by: MatrixBy }) {
  const scope = useScope();
  const { change } = useMap();
  const at = useChosen();
  useEscape(() => (at.cell || at.row || at.column != null) && at.choose(null));
  const chosen = at.cell?.row ?? at.row;
  const above = useMemo(() => insideOf(data.rows), [data]);
  const [open, setOpen] = useState(() => new Set(above.get(chosen ?? '')?.map((r) => r.key)));
  const works = useMemo(() => new Map(data.works.map((w) => [String(w.id), w])), [data]);
  const nameOfColumn = (c: Matrix['columns'][number]) => (by === 'work' ? shortWork(works.get(c.key)!) : c.label);
  const wayTo = (r: SourceRow) => [...above.get(r.key)!, r].map((x) => x.label).join(' › ');

  const rows = useMemo(() => data.rows.flatMap((r, i) => {
    if (above.get(r.key)!.some((x) => !open.has(x.key))) return [];
    const holds = (data.rows[i + 1]?.depth ?? 0) > r.depth;
    return [{
      key: r.key, name: r.label, depth: r.depth, total: r.count, detail: r.depth || PLAIN.includes(r.key.split('/')[0]) ? undefined : r.kind,
      title: tr`${wayTo(r)} (${r.depth ? LEVELS[r.level] ?? r.level : r.kind}): ${times(r.count)} em ${inWorks(r.works)}`,
      opened: holds ? open.has(r.key) : undefined,
      open: holds ? () => setOpen((before) => { const next = new Set(before); if (!next.delete(r.key)) next.add(r.key); return next; }) : undefined,
    }];
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [data, open]);
  const { columns, cells } = useMemo(() => ({
    cells: new Map(data.rows.map((r) => [r.key, new Map(r.cells.map((x): [string, Cell] => {
      const column = data.columns[x.column];
      return [column.key, { value: x.share * 100, text: x.ids.length, says: tr`${wayTo(r)} em ${nameOfColumn(column)}: ${x.ids.length} de ${ofSources(column.count)} (${percent(x.share)}).` }];
    }))])),
    columns: data.columns.map((c) => ({
      key: c.key, name: nameOfColumn(c), total: c.count,
      title: `${by === 'work' ? c.label : `${c.label}, ${inWorks(c.works.length)}`}: ${ofSources(c.count)}`,
      open: by !== 'work' && c.more ? () => change({ [FILTER[by]]: c.key, s: null }, true) : undefined,
    })),
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [data]);

  const row = data.rows.find((r) => r.key === chosen);
  const n = data.columns.findIndex((c) => c.key === (at.cell?.column ?? at.column));
  const column = data.columns[n];
  const inColumn = (r: SourceRow) => r.cells.find((c) => c.column === n)?.ids ?? [];
  const ids = at.cell ? row && inColumn(row) : row ? [...new Set(row.cells.flatMap((c) => c.ids))] : column && data.rows.filter((r) => !r.depth).flatMap(inColumn);

  /** All the sources, also those that did not fit and those inside others, which say what they are in. */
  const sheet = async (): Promise<Row[]> => {
    const top = data.rows.filter((r) => !r.depth).length;
    const whole = top < (data.single ? data.total : data.shared) ? await api.sourceMatrix(scope, by, data.single, true) : data;
    const way = insideOf(whole.rows);
    return [
      [tr`Tipo`, tr`Nível`, tr`Dentro de (vazio para somar)`, tr`Fonte`, tr`Obras que citam`, tr`Citações`, ...whole.columns.map((c) => `${by === 'work' ? fullWork(works.get(c.key)!) : c.label} [${c.count}]`)],
      ...whole.rows.map((r) => {
        const found = new Map(r.cells.map((c) => [c.column, c.ids.length]));
        return [r.kind, LEVELS[r.level] ?? r.level, way.get(r.key)!.map((x) => x.label).join(' › '), r.label, r.works, r.count, ...whole.columns.map((_, i) => found.get(i) ?? 0)];
      }),
    ];
  };
  return (
    <WithPanel panel={ids?.length ? (
      <Passages key={`${at.cell?.column ?? at.column}|${chosen}`} ids={ids} title={row ? wayTo(row) : cut(column.label, 160)} onBack={() => at.choose(null)}
        note={row ? <>{column && <>{cut(column.label, 160)} · </>}<button className="link" onClick={() => change({ ver: null, s: row.key, corte: null }, true)}>{tr`Ver na árvore`}</button></> : tr`de ${column.count} citações de fontes, só as que estão nas linhas`} />
    ) : <About by={by} />}>
      <div className="min-w-0">
        <Heat rows={rows} columns={columns} cells={cells} total={tr`Citações`}
          action={<ExportCsv name={tr`fontes-por-${{ work: tr`obra`, collection: tr`colecao`, current: tr`corrente` }[by]}${!data.single && tr`-em-duas-ou-mais`}`} rows={sheet} />}
          hint={tr`O número é o de citações, e a cor, a parte que elas são das fontes da coluna. Clique nele, numa fonte ou num nome para ler os trechos; ▸ abre os fundos e as séries.`} />
        <Checked of={data.reviewed} />
      </div>
    </WithPanel>
  );
}

function About({ by }: { by: MatrixBy }) {
  return (
    <>
      <h2 className="title mb-2">{tr`Quem usa cada fonte`}</h2>
      <p className="text-xs text-muted">{tr`Uma fonte conta também o que está nos seus fundos e séries. As caixas e os anos estão na Árvore.`}</p>
      <p className="text-xs text-muted mt-2">{tr`A cor compara cada célula com o total da sua coluna, que é o número embaixo do nome: assim, uma obra com mais de mil citações de fontes não apaga as outras. Quando esse total é pequeno, a cor diz pouco.`}</p>
      <p className="text-xs text-muted mt-2">{tr`Uma coluna vazia é de quem só usa fontes que nenhuma outra obra cita. Elas aparecem em`} <strong>{tr`Todas as fontes`}</strong>.</p>
      {by !== 'work' && <p className="text-xs text-muted mt-2">{by === 'collection' ? tr`Uma obra que está em duas coleções conta nas duas, e só uma vez no total da linha.` : tr`Uma obra que está em duas correntes conta nas duas, e só uma vez no total da linha.`}</p>}
    </>
  );
}
