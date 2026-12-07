// Parse supplied text only. Never resolve project plugins/config, import target modules, or execute source.
const fs = require("node:fs");
const ts = require(process.argv[2]);
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const files = input.map(({ path, text }) => {
  const source = ts.createSourceFile(path, text, ts.ScriptTarget.Latest, true);
  const line = (n) =>
    source.getLineAndCharacterOfPosition(n.getStart(source)).line + 1;
  if (source.parseDiagnostics.length)
    return { path, error: true, imports: [], symbols: [] };
  const imports = [],
    symbols = [];
  function visit(n) {
    if (
      (ts.isImportDeclaration(n) || ts.isExportDeclaration(n)) &&
      n.moduleSpecifier &&
      ts.isStringLiteral(n.moduleSpecifier)
    ) {
      // Declaration-level `import type` / `export type` only. Inline `type` specifiers can
      // survive as side-effect imports under some compiler settings, so they are not flagged.
      const typeOnly = ts.isExportDeclaration(n)
        ? n.isTypeOnly
        : !!n.importClause && n.importClause.isTypeOnly;
      const record = {
        specifier: n.moduleSpecifier.text,
        line: line(n),
        kind: ts.isExportDeclaration(n) ? "re-export" : "import",
      };
      if (typeOnly) record.type_only = true;
      imports.push(record);
    } else if (
      ts.isCallExpression(n) &&
      n.arguments.length >= 1 &&
      ts.isStringLiteral(n.arguments[0])
    ) {
      // Literal specifiers only: a computed import(name) stays unknown, never guessed.
      const callee = n.expression;
      const mock =
        ts.isPropertyAccessExpression(callee) &&
        ts.isIdentifier(callee.expression) &&
        ["vi", "jest"].includes(callee.expression.text) &&
        ["mock", "doMock"].includes(callee.name.text);
      if (callee.kind === ts.SyntaxKind.ImportKeyword || mock)
        imports.push({
          specifier: n.arguments[0].text,
          line: line(n),
          kind: mock ? "mock" : "dynamic-import",
        });
    } else if (
      ts.isImportEqualsDeclaration(n) &&
      ts.isExternalModuleReference(n.moduleReference) &&
      n.moduleReference.expression &&
      ts.isStringLiteral(n.moduleReference.expression)
    ) {
      imports.push({
        specifier: n.moduleReference.expression.text,
        line: line(n),
        kind: "import",
      });
    }
    ts.forEachChild(n, visit);
  }
  visit(source);
  for (const n of source.statements) {
    if (n.name && ts.isIdentifier(n.name))
      symbols.push({
        name: n.name.text,
        kind: ts.isClassDeclaration(n)
          ? "class"
          : ts.isFunctionDeclaration(n)
            ? "function"
            : "declaration",
        line: line(n),
      });
    if (ts.isVariableStatement(n))
      for (const d of n.declarationList.declarations) {
        if (ts.isIdentifier(d.name))
          symbols.push({ name: d.name.text, kind: "variable", line: line(d) });
      }
  }
  return { path, imports, symbols };
});
process.stdout.write(JSON.stringify({ version: ts.version, files }));
