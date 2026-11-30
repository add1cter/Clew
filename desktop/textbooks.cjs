const fs = require('node:fs');
const path = require('node:path');

function boundTextbookPath(dataDir, bookId) {
  if (typeof bookId !== 'string' || !/^[A-Za-z0-9_-]{1,100}$/.test(bookId)) throw new Error('Invalid textbook ID.');
  let books;
  try { books = JSON.parse(fs.readFileSync(path.join(dataDir, 'textbook-bindings.json'), 'utf8')); }
  catch { throw new Error('Link the textbook file on this computer first.'); }
  const value = books[bookId]?.path;
  if (typeof value !== 'string' || !path.isAbsolute(value)) throw new Error('Link the textbook file on this computer first.');
  let file;
  try { file = fs.realpathSync(value); }
  catch { throw new Error('The textbook moved or is missing. Link it again.'); }
  const extension = path.extname(file).toLowerCase();
  if (!['.pdf', '.epub'].includes(extension) || !fs.statSync(file).isFile()) throw new Error('Only linked PDF and EPUB textbooks can be opened.');
  const handle = fs.openSync(file, 'r');
  try {
    const header = Buffer.alloc(5);
    fs.readSync(handle, header, 0, 5, 0);
    if (extension === '.pdf' ? header.toString('ascii') !== '%PDF-' : header.toString('ascii', 0, 2) !== 'PK') {
      throw new Error('This file is not a valid textbook. Link it again.');
    }
  } finally { fs.closeSync(handle); }
  return file;
}

module.exports = { boundTextbookPath };
