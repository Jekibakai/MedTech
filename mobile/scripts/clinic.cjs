// Compile the same workflow components to React Native hosts. No HTML runtime or WebView.
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');

const source = path.resolve(__dirname, '../../web/src');
const out = path.resolve(__dirname, '../src/clinic/generated');
fs.mkdirSync(out, { recursive: true });
for (const page of ['Booking', 'Clinical', 'Demand', 'Travel', 'Angime', 'Radar', 'core']) {
  const file = page + (page === 'core' ? '.ts' : '.tsx');
  let code = fs.readFileSync(path.join(source, file), 'utf8');
  code = code.replace(/from ['"]lucide-react['"]/g, "from '../icons'")
    .replace(/from ['"]\.\/platform['"]/g, "from '../hosts'");
  const js = ts.transpileModule(code, {
    fileName: file,
    compilerOptions: {
      target: ts.ScriptTarget.ES2022,
      module: ts.ModuleKind.ESNext,
      jsx: ts.JsxEmit.React,
      jsxFactory: 'native.element',
      jsxFragmentFactory: 'native.Fragment',
    },
  }).outputText;
  if (/\b(window\.|navigator\.|new FormData|document.hidden|crypto.randomUUID)/.test(js))
    throw Error('Missing native binding in ' + file);
  const dest = path.join(out, page + '.js');
  const result = (page === 'core' ? '' : "import * as native from '../hosts';\n") + js;
  if (!fs.existsSync(dest) || fs.readFileSync(dest, 'utf8') !== result) fs.writeFileSync(dest, result);
}
