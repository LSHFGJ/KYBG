import { describe, expect, test } from 'bun:test';
import { classifyForbiddenPath, inspectTextContent, isBinaryBytes } from './rules.ts';
import { syntheticUnixHome, syntheticWinDrive } from './test_helpers.ts';

describe('path policy classification', () => {
  test('rejects newly added docs, media, logs, env, db, and binaries', () => {
    const cases: readonly [string, string, string][] = [
      ['docs/guide.md', 'A', 'forbidden-doc'],
      ['notes.txt', 'A', 'forbidden-doc'],
      ['README', 'A', 'forbidden-doc'],
      ['assets/logo.png', 'A', 'forbidden-media'],
      ['run.log', 'M', 'forbidden-log'],
      ['.env.local', 'M', 'forbidden-env'],
      ['data/local.sqlite', 'A', 'forbidden-db'],
      ['bin/app.exe', 'A', 'forbidden-binary'],
      ['.ds_store', 'A', 'forbidden-os-state'],
    ];

    for (const [filePath, status, expectedRule] of cases) {
      expect(classifyForbiddenPath(filePath, status)?.rule).toBe(expectedRule);
    }
  });

  test('permits LICENSE, env examples, source, config, and test synthetics', () => {
    const allowed: readonly [string, string][] = [
      ['LICENSE', 'A'],
      ['LICENSE', 'M'],
      ['.env.example', 'A'],
      ['src/main.ts', 'A'],
      ['native/app.go', 'A'],
      ['config/app.json', 'A'],
      ['tools/quality/staged.test.ts', 'A'],
    ];

    for (const [filePath, status] of allowed) {
      expect(classifyForbiddenPath(filePath, status)).toBeNull();
    }
  });

  test('detects binary content by NUL byte or magic header', () => {
    expect(isBinaryBytes(new Uint8Array([0x7f, 0x45, 0x4c, 0x46, 0x00]))).toBe(true);
    expect(isBinaryBytes(new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]))).toBe(true);
    expect(isBinaryBytes(new TextEncoder().encode('Saved — ✓ café\n'))).toBe(false);
  });
});

describe('content policy: private paths, secrets, and CJK text', () => {
  test('rejects private paths while permitting URLs, system paths, and placeholders', () => {
    const badText = [
      `const a = "${syntheticUnixHome('Users', 'alice', 'repo')}";`,
      `const b = "${syntheticUnixHome('home', 'bob', 'dev/app')}";`,
      `const c = "${syntheticWinDrive('C', 'Users', 'alice', 'key')}";`,
      `const d = "${['', 'mnt', 'c', 'Users', 'alice', 'proj'].join('/')}";`,
      `const e = "file://${syntheticUnixHome('Users', 'alice', 'doc')}";`,
    ].join('\n');
    const bad = inspectTextContent('src/paths.ts', badText);
    expect(bad).toHaveLength(5);
    expect(bad.every((v) => v.rule === 'private-path')).toBe(true);

    const safeText = [
      '#!/usr/bin/env sh',
      'const url = "https://example.com/home/user/docs";',
      `const tpl = "${syntheticUnixHome('Users', '<user>', 'repo')}";`,
      `const sys = "${syntheticWinDrive('C', 'Windows', 'System32', 'cmd.exe')}";`,
    ].join('\n');
    expect(inspectTextContent('scripts/safe.ts', safeText)).toEqual([]);
  });

  test('rejects secret key materials and token patterns', () => {
    const pem = ['-----BEGIN', 'RSA', 'PRIVATE', 'KEY-----'].join(' ');
    const aws = 'AKIA' + 'X7'.repeat(8);
    const gh = ['ghp', 'A'.repeat(24)].join('_');
    const sk = ['sk', 'proj', 'B'.repeat(24)].join('-');
    const dsn = 'postgres://' + ['appuser', 'rawpass'].join(':') + '@db.internal/app';

    const violations = inspectTextContent(
      'src/secrets.ts',
      [pem, aws, gh, sk, dsn].join('\n'),
    );
    expect(violations).toHaveLength(5);
    expect(violations.every((v) => v.rule === 'secret-material')).toBe(true);
  });

  test('rejects accidental CJK text constructed via codepoints while permitting typography', () => {
    const han = String.fromCodePoint(0x4e2d, 0x6587);
    const kana = String.fromCodePoint(0x3042, 0x3044);
    const hangul = String.fromCodePoint(0xd55c, 0xae00);

    expect(classifyForbiddenPath(`src/${han}.ts`, 'A')?.rule).toBe('non-english-text');
    const textViolations = inspectTextContent(
      'src/copy.ts',
      [
        'export const ok = "Saved — ✓ résumé → done";',
        `export const bad1 = "${han}";`,
        `export const bad2 = "${kana}";`,
        `export const bad3 = "${hangul}";`,
      ].join('\n'),
    );
    expect(textViolations.map((v) => `${v.line}:${v.rule}`)).toEqual([
      '2:non-english-text',
      '3:non-english-text',
      '4:non-english-text',
    ]);
  });
});
