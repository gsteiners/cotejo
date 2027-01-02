import type { ReactNode } from 'react';
import { tr } from '../src/lang';
import { Dialog, Empty } from '../src/ui';

/** The screens that need the computer of who uses the program: they say what each is for, and where it is. */
const only = () => <p className="text-muted">{tr`Isto só funciona no programa instalado, porque precisa do seu computador.`} <a className="link" href="https://github.com/gsteiners/cotejo/releases/latest" target="_blank" rel="noreferrer">{tr`Instalar o Cotejo`}</a></p>;
const Screen = ({ title, children }: { title: string; children: ReactNode }) => <Empty title={title}><p className="mb-4">{children}</p>{only()}</Empty>;

export const Zotero = () => <Screen title="Zotero">{tr`Aqui você escolhe as coleções do seu Zotero. As obras vêm com os dados e os PDFs de lá, e os destaques e as notas de leitura vão e voltam.`}</Screen>;
export const Maxqda = () => <Screen title="MAXQDA">{tr`Aqui as obras, com os trechos e os códigos, vão para um projeto do MAXQDA.`}</Screen>;
export const TabletBooks = () => <Screen title={tr`Livros no tablet`}>{tr`Aqui as obras vão para o leitor do Cotejo em um tablet ou celular com Android, com as citações e os destaques, e o que você corrige lá volta.`}</Screen>;

export const ImportDialog = ({ onClose }: { onClose: () => void }) => (
  <Dialog title={tr`Importar`} onClose={onClose}>
    <p className="mb-4">{tr`Aqui você traz um PDF, um EPUB ou uma lista em BibTeX. O Cotejo lê o arquivo, encontra as notas e diz quem cada uma cita.`}</p>
    {only()}
  </Dialog>
);
