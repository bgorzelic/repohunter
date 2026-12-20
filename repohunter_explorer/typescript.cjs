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
  // No type checker or project loading. Omit CommonJS links throughout a file
  // if it binds its own require, even when a binding only applies to one block.
  let localRequire = false;
  function visit(n) {
    if (
      n.name && ts.isIdentifier(n.name) && n.name.text === "require" &&
      (ts.isVariableDeclaration(n) || ts.isParameter(n) || ts.isBindingElement(n) ||
        ts.isFunctionDeclaration(n) || ts.isFunctionExpression(n) || ts.isClassDeclaration(n) ||
        ts.isImportSpecifier(n) || ts.isImportClause(n) || ts.isNamespaceImport(n) ||
        ts.isImportEqualsDeclaration(n))
    ) localRequire = true;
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
      // CommonJS require("literal") only; require(name) and require.resolve() stay unmapped.
      const cjs =
        ts.isIdentifier(callee) &&
        callee.text === "require" &&
        n.arguments.length === 1;
      const mock =
        ts.isPropertyAccessExpression(callee) &&
        ts.isIdentifier(callee.expression) &&
        ["vi", "jest"].includes(callee.expression.text) &&
        ["mock", "doMock"].includes(callee.name.text);
      if (callee.kind === ts.SyntaxKind.ImportKeyword || mock || cjs)
        imports.push({
          specifier: n.arguments[0].text,
          line: line(n),
          kind: cjs ? "require" : mock ? "mock" : "dynamic-import",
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
  return { path, imports: localRequire ? imports.filter((i) => i.kind !== "require") : imports, symbols };
});
process.stdout.write(JSON.stringify({ version: ts.version, files }));
