'use strict';

const mineflayer = require('mineflayer');
const { mineflayer: mineflayerViewer } = require('prismarine-viewer');

const host = process.env.MC_HOST || '127.0.0.1';
const port = parseInt(process.env.MC_PORT || '25565', 10);
const username = process.env.MC_USER || 'MinePanelCCTV';
const version = process.env.MC_VERSION || undefined;
const viewerPort = parseInt(process.env.VIEWER_PORT || '3007', 10);
const viewDistance = parseInt(process.env.VIEW_DISTANCE || '4', 10);
const firstPerson = process.env.FIRST_PERSON !== 'false';

console.log(`[spectator] Connecting to ${host}:${port} as ${username} (viewer :${viewerPort})`);

const bot = mineflayer.createBot({
  host,
  port,
  username,
  version,
  auth: 'offline',
});

bot.once('spawn', () => {
  bot.physicsEnabled = false;
  console.log('[spectator] Spawned in world (physics disabled) — starting prismarine-viewer WebGL server');
  mineflayerViewer(bot, {
    port: viewerPort,
    firstPerson,
    viewDistance,
  });
});

bot.on('kicked', (reason) => console.log('[spectator] Kicked:', reason));
bot.on('error', (err) => console.error('[spectator] Error:', err.message));
bot.on('end', () => console.log('[spectator] Disconnected.'));
