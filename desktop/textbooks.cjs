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

function textbookExcerptPath(dataDir, fileName) {
  if (typeof fileName !== 'string' || fileName.length > 230 || fileName !== path.basename(fileName)
      || /[\\/\x00-\x1f]/.test(fileName) || !fileName.endsWith('.pdf')) throw new Error('Invalid textbook excerpt.');
  const root = fs.realpathSync(path.join(dataDir, 'textbook-excerpts'));
  const file = fs.realpathSync(path.join(root, fileName));
  const relative = path.relative(root, file);
  if (!relative || relative.startsWith('..') || path.isAbsolute(relative) || !fs.statSync(file).isFile()) throw new Error('Invalid textbook excerpt.');
  const handle = fs.openSync(file, 'r');
  try {
    const header = Buffer.alloc(5); fs.readSync(handle, header, 0, 5, 0);
    if (header.toString('ascii') !== '%PDF-') throw new Error('Invalid textbook excerpt.');
  } finally { fs.closeSync(handle); }
  return file;
}

module.exports = { boundTextbookPath, textbookExcerptPath };
