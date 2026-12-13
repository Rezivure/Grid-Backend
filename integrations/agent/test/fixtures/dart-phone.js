import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';

export class DartPhone {
  pending = new Map();
  nextId = 0;
  constructor() {
    this.process = spawn(process.env.GRID_DART_EXECUTABLE, [
      `--packages=${process.env.GRID_DART_PACKAGES}`,
      fileURLToPath(new URL('../dart_phone/main.dart', import.meta.url)),
    ], { stdio: ['pipe', 'pipe', 'inherit'] });
    createInterface({ input: this.process.stdout }).on('line', line => {
      if (!line.startsWith('GRID_TEST:')) return;
      const { id, result, error } = JSON.parse(line.slice(10));
      const pending = this.pending.get(id);
      if (!pending) return;
      this.pending.delete(id);
      clearTimeout(pending.timer);
      if (error) pending.reject(Object.assign(new Error(`Dart phone: ${JSON.stringify(error)}`), error));
      else pending.resolve(result);
    });
    const fail = error => {
      this.failure = error;
      for (const p of this.pending.values()) {
        clearTimeout(p.timer);
        p.reject(error);
      }
      this.pending.clear();
    };
    this.process.on('error', fail);
    this.process.on('exit', code => fail(new Error(`Dart phone exited (${code})`)));
    this.crypto = { onRoomJoin: (...a) => this.call('onRoomJoin', a),
      encryptRoomEvent: (...a) => this.call('encryptRoomEvent', a) };
  }
  call(method, args = []) {
    if (this.failure) return Promise.reject(this.failure);
    return new Promise((resolve, reject) => {
      const id = ++this.nextId;
      const timer = setTimeout(() => { this.pending.delete(id); reject(new Error(`Dart ${method} timed out`)); }, 45000);
      this.pending.set(id, { resolve, reject, timer });
      this.process.stdin.write(JSON.stringify({ id, method, args }) + '\n');
    });
  }
  start() { return this.call('start'); }
  createRoom(...a) { return this.call('createRoom', a); }
  getJoinedRoomMembers(...a) { return this.call('getJoinedRoomMembers', a); }
  sendMessage(...a) { return this.call('sendMessage', a); }
  doRequest(...a) { return this.call('doRequest', a); }
  async stop() {
    if (this.failure || this.process.exitCode !== null) return;
    try { await this.call('stop'); }
    finally { this.process.kill(); }
  }
}
