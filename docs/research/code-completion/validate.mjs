// Synthetic fixtures only: compile Svelte; typecheck and exercise TypeScript.
import ts from 'typescript';
import { compile } from 'svelte/compiler';
import vm from 'node:vm';
let input = '';
for await (const chunk of process.stdin) input += chunk;
const results = JSON.parse(input).map(({language, code, check}) => {
  try {
    if (language === 'svelte') {
      compile(code, {filename: 'Fixture.svelte', generate: false});
      return {syntax: true, behavior: null};
    }
    const file = '/synthetic-completion.ts';
    const opts = {noEmit: true, strict: true, types: [], target: ts.ScriptTarget.ES2022};
    const host = ts.createCompilerHost(opts);
    const original = host.getSourceFile.bind(host);
    host.getSourceFile = (name, version, ...rest) => name === file
      ? ts.createSourceFile(file, code, version, true) : original(name, version, ...rest);
    const program = ts.createProgram([file], opts, host);
    const errors = ts.getPreEmitDiagnostics(program);
    if (errors.length) return {syntax: false, behavior: false,
      error: ts.flattenDiagnosticMessageText(errors[0].messageText, ' ')};
    const js = ts.transpile(code+'\n'+check, {target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS});
    try {
      vm.runInNewContext(js, {exports: {}}, {timeout: 100});
      return {syntax: true, behavior: true};
    } catch (e) { return {syntax: true, behavior: false, error: String(e)}; }
  } catch (e) { return {syntax: false, behavior: false, error: String(e.message).split('\n')[0]}; }
});
console.log(JSON.stringify(results));
