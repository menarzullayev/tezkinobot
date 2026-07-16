import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const DATA_PATH = join(__dirname, '..', 'data', 'index.json');

function load() {
  try {
    return JSON.parse(readFileSync(DATA_PATH, 'utf8'));
  } catch {
    return {};
  }
}

function save(map) {
  mkdirSync(dirname(DATA_PATH), { recursive: true });
  writeFileSync(DATA_PATH, JSON.stringify(map, null, 2));
}

export function getEntry(id) {
  return load()[id] || null;
}

export function upsertEntry(entry) {
  const map = load();
  map[entry.id] = entry;
  save(map);
  return entry;
}

export function listEntries() {
  return Object.values(load());
}
