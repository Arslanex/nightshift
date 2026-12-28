import { Button } from "./Button";

type Props = { offset: number; size: number; total: number; onMove: (offset: number) => void };

// Liste sayfaları. Tek sayfaya sığan listede hiçbir şey göstermez.
export function Pager({ offset, size, total, onMove }: Props) {
  if (total <= size) return null;
  return (
    <nav className="ui-pager" aria-label="Liste sayfaları">
      <Button type="button" disabled={offset === 0} onClick={() => onMove(Math.max(0, offset - size))}>
        Önceki
      </Button>
      <span className="ui-muted">
        {offset + 1}–{Math.min(offset + size, total)} / {total}
      </span>
      <Button type="button" disabled={offset + size >= total} onClick={() => onMove(offset + size)}>
        Sonraki
      </Button>
    </nav>
  );
}
