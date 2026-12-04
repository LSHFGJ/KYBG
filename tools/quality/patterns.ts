export const DOC_EXTS = new Set([
  '.md', '.markdown', '.mdx', '.txt', '.rst', '.adoc', '.asciidoc',
  '.org', '.rtf', '.doc', '.docx', '.odt', '.pdf', '.ppt', '.pptx',
  '.xls', '.xlsx', '.epub', '.pages', '.key', '.numbers', '.tex',
]);

export const DOC_BASENAMES = new Set([
  'readme', 'changelog', 'contributing', 'notes', 'todo',
  'design', 'spec', 'plan', 'adr', 'rfc', 'prd',
]);

export const MEDIA_EXTS = new Set([
  '.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.ico', '.icns',
  '.tif', '.tiff', '.avif', '.heic', '.heif', '.psd', '.raw',
  '.mp3', '.wav', '.flac', '.ogg', '.aac', '.m4a', '.wma',
  '.mp4', '.mov', '.avi', '.mkv', '.webm', '.flv', '.wmv', '.m4v',
]);

export const LOG_EXTS = new Set([
  '.log', '.out', '.trace', '.har', '.pcap', '.pcapng', '.dmp',
  '.mdmp', '.hdmp', '.core', '.stackdump', '.crash',
  '.heapsnapshot', '.cpuprofile',
]);

export const LOG_BASENAMES = new Set([
  'transcript.jsonl',
  'transcript_full.jsonl',
]);

export const DB_EXTS = new Set([
  '.db', '.sqlite', '.sqlite3', '.db-wal', '.db-shm', '.db-journal',
  '.sqlite-wal', '.sqlite-shm', '.mdb', '.accdb', '.ldb', '.rdb',
]);

export const OS_STATE_BASENAMES = new Set([
  '.ds_store',
  'thumbs.db',
  'desktop.ini',
]);

export const BINARY_EXTS = new Set([
  '.exe', '.dll', '.so', '.dylib', '.a', '.lib', '.o', '.obj',
  '.bin', '.dat', '.wasm', '.class', '.jar', '.war', '.pyc', '.pyo',
  '.node', '.app', '.dmg', '.pkg', '.deb', '.rpm', '.msi',
  '.zip', '.tar', '.gz', '.tgz', '.bz2', '.xz', '.7z', '.rar',
  '.zst', '.iso', '.ttf', '.otf', '.woff', '.woff2', '.eot',
]);

export const ENV_TEMPLATE_NAMES = new Set([
  '.env.example',
  '.env.sample',
  '.env.template',
]);

export const MAGIC_PREFIXES: readonly (readonly number[])[] = [
  [0x7f, 0x45, 0x4c, 0x46],
  [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a],
  [0xff, 0xd8, 0xff],
  [0x25, 0x50, 0x44, 0x46, 0x2d],
  [0x50, 0x4b, 0x03, 0x04],
  [0xfe, 0xed, 0xfa, 0xce],
  [0xfe, 0xed, 0xfa, 0xcf],
  [0xce, 0xfa, 0xed, 0xfe],
  [0xcf, 0xfa, 0xed, 0xfe],
  [0xca, 0xfe, 0xba, 0xbe],
];

export const URL_HTTP_RE = /https?:\/\/[^\s"'`<>()]+/g;
export const PLACEHOLDER_RE = /<[^>\s]+>|\$\{[^}]+\}|\$[A-Z_][A-Z0-9_]*|%[A-Z_][A-Z0-9_]*%/i;
export const BIDI_CONTROL_RE = /[\u202A-\u202E\u2066-\u2069]/;
export const CJK_TEXT_RE =
  /[\u1100-\u11FF\u3000-\u303F\u3040-\u30FF\u3400-\u4DBF\u4E00-\u9FFF\uAC00-\uD7AF\uF900-\uFAFF\uFF01-\uFF5E\uFF65-\uFF9F]/;

export const PRIVATE_PATH_PATTERNS: readonly RegExp[] = [
  /(?:^|[\s"'`(=:,;]|file:\/\/)(\/(?:Users|home)\/[A-Za-z0-9._-]+(?:\/[^\s"'`<>|\\()[\]{}]*)*)/g,
  /(?:^|[\s"'`(=:,;]|file:\/\/)(\/root\/[^\s"'`<>|\\()[\]{}]+)/g,
  /(?:^|[\s"'`(=:,;]|file:\/\/)(\/(?:mnt\/[a-z]|cygdrive\/[a-z]|Volumes|(?:private\/)?var\/folders)\/[^\s"'`<>|\\()[\]{}]+)/g,
  /(?:^|[\s"'`(=:,;]|file:\/\/\/)([A-Za-z]:\\+(?![Ww]indows(?:\\|$))[^\s"'`<>|]+)/g,
  /(?:^|[\s"'`(=:,;]|file:\/\/\/)([A-Za-z]:\/(?:Users|Documents and Settings|ProgramData|AppData|work|workspace|workspaces|projects|repos|dev|Desktop|Documents|Downloads)\b[^\s"'`<>|]*)/gi,
];

export const SECRET_PATTERNS: readonly RegExp[] = [
  /-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----/,
  /\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/,
  /\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{22,})\b/,
  /\bglpat-[A-Za-z0-9_-]{20,}\b/,
  /\bxox[baprs]-[0-9A-Za-z-]{10,}\b/,
  /\bAIza[0-9A-Za-z_-]{35}\b/,
  /\b(?:sk-ant-[A-Za-z0-9_-]{20,}|sk-(?:proj|svcacct|admin)-[A-Za-z0-9_-]{20,}|[sr]k_live_[0-9A-Za-z]{16,})\b/,
  /\b(?:npm_[A-Za-z0-9]{36}|pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{20,})\b/,
  /\b(?:postgres|postgresql|mysql|mongodb(?:\+srv)?|redis|amqps?):\/\/[^:\s"'`<>]+:[^@\s"'`<>]+@[^\s"'`<>]+/i,
];
