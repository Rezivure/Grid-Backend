// Stop at the point where pairing handoff can interrupt a received room key.
import { MatrixClient } from '@vector-im/matrix-bot-sdk';
import { runWorker } from '../../worker.js';

const processSync = MatrixClient.prototype.processSync;
MatrixClient.prototype.processSync = async function (batch, ...args) {
  if (batch.to_device?.events?.some(event => event.type === 'm.room.encrypted')) {
    process.kill(process.pid, 'SIGTERM');
    await new Promise(() => {});
  }
  return processSync.call(this, batch, ...args);
};
await runWorker(process.argv[2]);
