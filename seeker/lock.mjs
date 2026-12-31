// Use the runtime's authenticated encryption. Never write the key to disk.
import { randomBytes, pbkdf2Sync, createCipheriv } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';

const input = process.argv[2];
const password = readFileSync(0);
if (password.length < 16) throw new Error('Missing password');
const salt = randomBytes(16), iv = randomBytes(12);
const key = pbkdf2Sync(password, salt, 600000, 32, 'sha256');
const cipher = createCipheriv('aes-256-gcm', key, iv);
const encrypted = Buffer.concat([cipher.update(readFileSync(input)), cipher.final(), cipher.getAuthTag()]);
const encode = b => b.toString('base64');
const data = JSON.stringify([encode(salt), encode(iv), encode(encrypted)]);
writeFileSync(input + '.locked.html', `<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>Job Seeker · 个人报告</title>
<style>body{margin:0;background:#f3f6f7;color:#122c32;font:16px system-ui}
form{margin:15vh auto;max-width:380px;padding:24px}input,button{padding:10px;font:inherit;width:100%;box-sizing:border-box;margin-bottom:12px}
button{color:white;background:#08675e;border:none}iframe{width:100%;height:100vh;border:0}</style>
<form><h2>Job Seeker · 个人报告</h2><p>用 REPORT_PASSWORD 在本机解密。</p>
<input aria-label="报告密码" type="password" autocomplete="off" required>
<button>查看岗位</button><output></output></form>
<script>
const data=${data};
const form=document.querySelector('form');
form.onsubmit=async e=>{
  e.preventDefault();
  const field=form.querySelector('input');
  try{
    const [salt,iv,cipher]=data.map(s=>Uint8Array.from(atob(s),x=>x.charCodeAt(0)));
    const base=await crypto.subtle.importKey('raw',new TextEncoder().encode(field.value),'PBKDF2',false,['deriveKey']);
    field.value='';
    const key=await crypto.subtle.deriveKey({name:'PBKDF2',salt,iterations:600000,hash:'SHA-256'},base,{name:'AES-GCM',length:256},false,['decrypt']);
    const bytes=await crypto.subtle.decrypt({name:'AES-GCM',iv},key,cipher);
    const frame=document.createElement('iframe');
    frame.sandbox='allow-scripts allow-popups allow-popups-to-escape-sandbox';
    frame.srcdoc=new TextDecoder().decode(bytes);
    form.replaceWith(frame);
  }catch{form.querySelector('output').textContent='无法解密，请检查密码和文件，使用支持 Web Crypto 的浏览器打开。'}
};
</script></html>`, {mode:0o600});
