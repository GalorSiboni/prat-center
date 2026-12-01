/// <reference types="vite/client" />
import { parse } from 'yaml';
import hebrew from '../../locales/he.yml?raw';

const messages: Record<string, Record<string, string>> = parse(hebrew);

export function t(key: string, params: Record<string, string | number> = {}): string {
  const [section, name] = key.split('.');
  const template = messages[section]?.[name];
  if (typeof template !== 'string') throw new Error('Missing translation: ' + key);
  return template.replace(/\{(\w+)\}/g, (placeholder, parameter: string) =>
    params[parameter] === undefined ? placeholder : String(params[parameter]));
}

export function isolateReference(reference: string) {
  return '\u2066' + reference + '\u2069';
}
