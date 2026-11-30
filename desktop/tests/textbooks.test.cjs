const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { boundTextbookPath, textbookExcerptPath } = require('../textbooks.cjs');

test('external opening resolves only a bound local PDF or EPUB, never a caller-supplied path or executable', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'clew-textbooks-'));
  try {
    const pdf = path.join(root, 'book.pdf'); fs.writeFileSync(pdf, '%PDF-1.7 test');
    const executable = path.join(root, 'tool.exe'); fs.writeFileSync(executable, 'MZ');
    const fake = path.join(root, 'fake.pdf'); fs.writeFileSync(fake, 'MZ');
    const epub = path.join(root, 'book.epub'); fs.writeFileSync(epub, 'PK\x03\x04\x00');
    fs.writeFileSync(path.join(root, 'textbook-bindings.json'), JSON.stringify({
      medical: { path: pdf }, english: { path: epub }, unsafe: { path: executable }, fake: { path: fake }, relative: { path: 'book.pdf' }
    }));
    assert.equal(boundTextbookPath(root, 'medical'), fs.realpathSync(pdf));
    assert.equal(boundTextbookPath(root, 'english'), fs.realpathSync(epub));
    for (const id of ['../book.pdf', 'file:///book.pdf', 'missing', 'unsafe', 'fake', 'relative']) assert.throws(() => boundTextbookPath(root, id));
  } finally { fs.rmSync(root, { recursive: true, force: true }); }
});

test('external page copies must be PDFs inside the dedicated reading-copy folder', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'clew-reading-copy-'));
  try {
    const directory = path.join(root, 'textbook-excerpts'); fs.mkdirSync(directory);
    const file = path.join(directory, 'Clew-book-PDF68-72.pdf'); fs.writeFileSync(file, '%PDF-1.7');
    assert.equal(textbookExcerptPath(root, path.basename(file)), fs.realpathSync(file));
    for (const name of ['../private.pdf', 'folder\\page.pdf', 'https://example.org/book.pdf', 'file.exe']) {
      assert.throws(() => textbookExcerptPath(root, name));
    }
    fs.writeFileSync(path.join(directory, 'fake.pdf'), 'MZ');
    assert.throws(() => textbookExcerptPath(root, 'fake.pdf'));
  } finally { fs.rmSync(root, { recursive: true, force: true }); }
});
