import {
  BIDI_CONTROL_RE,
  BINARY_EXTS,
  CJK_TEXT_RE,
  DB_EXTS,
  DOC_BASENAMES,
  DOC_EXTS,
  ENV_TEMPLATE_NAMES,
  LOG_BASENAMES,
  LOG_EXTS,
  MAGIC_PREFIXES,
  MEDIA_EXTS,
  OS_STATE_BASENAMES,
  PLACEHOLDER_RE,
  PRIVATE_PATH_PATTERNS,
  SECRET_PATTERNS,
  URL_HTTP_RE,
} from './patterns.ts';

export interface TextViolation {
  rule: string;
  detail: string;
  line?: number;
}

interface PathParts {
  lowerBase: string;
  ext: string;
}

const UTF8_DECODER = new TextDecoder('utf-8', { fatal: true });

function splitPath(filePath: string): PathParts {
  const slashIdx = filePath.lastIndexOf('/');
  const base = slashIdx >= 0 ? filePath.slice(slashIdx + 1) : filePath;
  const lowerBase = base.toLowerCase();
  const dotIdx = lowerBase.lastIndexOf('.');
  const ext = dotIdx > 0 ? lowerBase.slice(dotIdx) : '';
  return { lowerBase, ext };
}

function isEnvFile(lowerBase: string): boolean {
  if (ENV_TEMPLATE_NAMES.has(lowerBase)) {
    return false;
  }
  return lowerBase === '.env' || lowerBase.startsWith('.env.');
}

function isLogFile(filePath: string, parts: PathParts): boolean {
  if (LOG_EXTS.has(parts.ext) || LOG_BASENAMES.has(parts.lowerBase)) {
    return true;
  }
  if (/^(?:npm|yarn|pnpm)-debug\.log/i.test(parts.lowerBase)) {
    return true;
  }
  return /(?:^|\/)(?:\.logs|raw-logs)\//i.test(filePath);
}

function isNewlyAdded(status: string): boolean {
  return status.startsWith('A') || status.startsWith('C') || status.startsWith('R');
}

function isDocumentPath(parts: PathParts): boolean {
  if (DOC_EXTS.has(parts.ext)) {
    return true;
  }
  return parts.ext === '' && DOC_BASENAMES.has(parts.lowerBase);
}

/**
 * Classifies forbidden repository paths, permitting existing root LICENSE and valid source/config/tests.
 */
export function classifyForbiddenPath(filePath: string, status: string): TextViolation | null {
  if (filePath === 'LICENSE') {
    return null;
  }
  const parts = splitPath(filePath);
  const added = isNewlyAdded(status);
  const checks: readonly [boolean, string, string][] = [
    [CJK_TEXT_RE.test(filePath), 'non-english-text', 'Non-English CJK characters are not allowed in repository paths'],
    [isEnvFile(parts.lowerBase), 'forbidden-env', 'Secret environment files are not allowed'],
    [DB_EXTS.has(parts.ext), 'forbidden-db', 'Database and local state files are not allowed'],
    [OS_STATE_BASENAMES.has(parts.lowerBase), 'forbidden-os-state', 'OS metadata files are not allowed'],
    [isLogFile(filePath, parts), 'forbidden-log', 'Private log and diagnostic files are not allowed'],
    [BINARY_EXTS.has(parts.ext), 'forbidden-binary', 'Binary artifacts are not allowed'],
    [added && isDocumentPath(parts), 'forbidden-doc', 'Newly added document files are not allowed'],
    [added && MEDIA_EXTS.has(parts.ext), 'forbidden-media', 'Newly added media files are not allowed'],
  ];

  for (const [matched, rule, detail] of checks) {
    if (matched) {
      return { rule, detail };
    }
  }
  return null;
}

function hasPrefix(bytes: Uint8Array, prefix: readonly number[]): boolean {
  if (bytes.length < prefix.length) {
    return false;
  }
  for (let i = 0; i < prefix.length; i += 1) {
    if (bytes[i] !== prefix[i]) {
      return false;
    }
  }
  return true;
}

/**
 * Detects whether a Git index blob is binary via NUL bytes, magic headers, or invalid UTF-8.
 */
export function isBinaryBytes(bytes: Uint8Array): boolean {
  if (bytes.length === 0) {
    return false;
  }
  if (bytes.includes(0) || MAGIC_PREFIXES.some((prefix) => hasPrefix(bytes, prefix))) {
    return true;
  }
  try {
    UTF8_DECODER.decode(bytes);
    return false;
  } catch {
    return true;
  }
}

export function decodeUtf8(bytes: Uint8Array): string {
  return UTF8_DECODER.decode(bytes);
}

function hasPrivatePath(line: string): boolean {
  const sanitized = line.replace(URL_HTTP_RE, ' ');
  for (const pattern of PRIVATE_PATH_PATTERNS) {
    const regex = new RegExp(pattern.source, pattern.flags);
    for (const match of sanitized.matchAll(regex)) {
      const candidate = match[1];
      if (candidate && !PLACEHOLDER_RE.test(candidate)) {
        return true;
      }
    }
  }
  return false;
}

function hasSecretMaterial(line: string): boolean {
  for (const pattern of SECRET_PATTERNS) {
    const match = line.match(pattern);
    if (match && !PLACEHOLDER_RE.test(match[0])) {
      return true;
    }
  }
  return false;
}

function inspectLine(lineText: string, lineNum: number): TextViolation[] {
  const lineChecks: readonly [boolean, string, string][] = [
    [hasPrivatePath(lineText), 'private-path', 'Absolute private path detected'],
    [hasSecretMaterial(lineText), 'secret-material', 'Secret key material or token pattern detected'],
    [CJK_TEXT_RE.test(lineText), 'non-english-text', 'Non-English CJK text detected'],
    [BIDI_CONTROL_RE.test(lineText), 'bidi-control', 'Bidirectional override control character is not allowed'],
  ];
  const found: TextViolation[] = [];

  for (const [matched, rule, detail] of lineChecks) {
    if (matched) {
      found.push({ rule, detail, line: lineNum });
    }
  }
  return found;
}

/**
 * Scans authored UTF-8 text for private paths, secrets, accidental CJK prose, and bidi controls.
 */
export function inspectTextContent(filePath: string, text: string): TextViolation[] {
  if (filePath === 'LICENSE') {
    return [];
  }
  const violations: TextViolation[] = [];
  const lines = text.split(/\r?\n/);

  for (let idx = 0; idx < lines.length; idx += 1) {
    violations.push(...inspectLine(lines[idx] ?? '', idx + 1));
  }
  return violations;
}
