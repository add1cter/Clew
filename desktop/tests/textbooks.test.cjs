const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { boundTextbookPath } = require('../textbooks.cjs');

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
