/**
 * Minimal RFC-4180 style CSV reader used by the profit calendar.
 * Handles a leading BOM, CRLF / LF / lone CR line endings, quoted fields with commas,
 * doubled quotes ("") and embedded newlines inside quotes. No dependencies.
 */

export interface CsvTable {
  header: string[];
  /** Raw records (each a list of cells) in file order, blank lines already dropped. */
  records: string[][];
  /** 1-based physical line number on which each record starts (for diagnostics). */
  lineNumbers: number[];
  /** true when the file ended inside an open quote (the trailing record is unreliable). */
  unterminatedQuote: boolean;
}

export function stripBom(text: string): string {
  return text.charCodeAt(0) === 0xfeff ? text.slice(1) : text;
}

export function parseCsvText(input: string): CsvTable {
  const text = stripBom(input);
  const all: string[][] = [];
  const starts: number[] = [];
  let cells: string[] = [];
  let cur = '';
  let inQuotes = false;
  let fieldWasQuoted = false;
  let line = 1;
  let recordStart = 1;
  let touched = false; // a quote or comma was seen on the current record (so it is not a blank line)

  const endField = () => {
    cells.push(cur);
    cur = '';
    fieldWasQuoted = false;
  };
  const endRecord = () => {
    endField();
    const blank = cells.length === 1 && cells[0].trim() === '' && !touched;
    if (!blank) {
      all.push(cells);
      starts.push(recordStart);
    }
    cells = [];
    touched = false;
  };

  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (inQuotes) {
      if (ch === '"') {
        if (text[i + 1] === '"') {
          cur += '"';
          i++;
        } else {
          inQuotes = false;
        }
      } else {
        if (ch === '\n') line++;
        cur += ch;
      }
      continue;
    }
    if (ch === '"' && cur === '' && !fieldWasQuoted) {
      inQuotes = true;
      fieldWasQuoted = true;
      touched = true;
      continue;
    }
    if (ch === ',') {
      touched = true;
      endField();
      continue;
    }
    if (ch === '\r' || ch === '\n') {
      if (ch === '\r' && text[i + 1] === '\n') i++;
      endRecord();
      line++;
      recordStart = line;
      continue;
    }
    cur += ch;
  }
  const unterminatedQuote = inQuotes;
  if (touched || cur.trim() !== '' || cells.length > 0) endRecord();

  const header = (all[0] ?? []).map((h) => h.trim());
  return {
    header,
    records: all.slice(1),
    lineNumbers: starts.slice(1),
    unterminatedQuote,
  };
}
