import * as XLSX from 'xlsx';

// Turns sheet rows into .xlsx bytes, set up like the web's downloadStudentsExcel: the phone column is
// text (so "+92..." keeps its plus) and the columns have the web's widths. Plain JavaScript (SheetJS),
// no native module; the bytes go to the share sheet.
export function studentsSheetBytes(rows: string[][], phoneCol = 3): Uint8Array {
  const ws = XLSX.utils.aoa_to_sheet(rows);
  const range = XLSX.utils.decode_range(ws['!ref'] || 'A1');
  for (let r = range.s.r; r <= range.e.r; r += 1) {
    const cell = ws[XLSX.utils.encode_cell({ r, c: phoneCol })];
    if (cell && cell.v) { cell.t = 's'; cell.z = '@'; }
  }
  ws['!cols'] = [{ wch: 15 }, { wch: 12 }, { wch: 25 }, { wch: 22 }, { wch: 20 }];
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, ws, 'Students');
  return new Uint8Array(XLSX.write(wb, { type: 'array', bookType: 'xlsx' }) as ArrayBuffer);
}
