// Exercise the same Web Crypto API used by the private viewer.
import { strict as assert } from 'node:assert';
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { execFileSync } from 'node:child_process';
const dir = mkdtempSync(join(tmpdir(), 'job-test-'));
try {
  const name = join(dir, 'report.html');
  const message = 'private fixture 校招';
  const password = 'fake-only-test-password';
  writeFileSync(name, message);
  execFileSync(process.execPath, ['seeker/lock.mjs', name], {input: password});
  const locked = readFileSync(name + '.locked.html','utf8');
  assert(!locked.includes(message) && !locked.includes(password));
  const [salt, iv, data] = JSON.parse(locked.match(/const data=(.+);/)[1]).map(s=>Buffer.from(s,'base64'));
  async function decode(pass) {
    const base=await crypto.subtle.importKey('raw',new TextEncoder().encode(pass),'PBKDF2',false,['deriveKey']);
    const key=await crypto.subtle.deriveKey({name:'PBKDF2',salt,iterations:600000,hash:'SHA-256'},base,{name:'AES-GCM',length:256},false,['decrypt']);
    return new TextDecoder().decode(await crypto.subtle.decrypt({name:'AES-GCM',iv},key,data));
  }
  assert.equal(await decode(password), message);
  await assert.rejects(decode('incorrect'));
} finally {
  rmSync(dir, {recursive:true,force:true});
}
