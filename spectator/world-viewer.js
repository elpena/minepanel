'use strict';

/**
 * Bot-less 3D World Viewer for MinePanel (based on prismarine-viewer standalone.js).
 * Reads the Minecraft world folder READ-ONLY and serves a Three.js WebGL 3D map
 * with zero game-server lag and no bot account required.
 *
 * Usage:
 *   WORLD_PATH=/world MC_VERSION=1.21.1 VIEWER_PORT=3008 node world-viewer.js
 */

const fs = require('fs');
const path = require('path');
const { standalone: standaloneViewer } = require('prismarine-viewer');

const worldPath = process.env.WORLD_PATH || '/world';
const version = process.env.MC_VERSION || '1.21.1';
const port = parseInt(process.env.VIEWER_PORT || '3008', 10);
const centerX = parseInt(process.env.CENTER_X || '0', 10);
const centerY = parseInt(process.env.CENTER_Y || '80', 10);
const centerZ = parseInt(process.env.CENTER_Z || '0', 10);
const viewDistance = parseInt(process.env.VIEW_DISTANCE || '4', 10);

if (!fs.existsSync(path.join(worldPath, 'region'))) {
  console.error(`[world-viewer] No region folder found at ${worldPath}/region`);
  process.exit(1);
}

console.log(`[world-viewer] Loading read-only world ${worldPath} (MC ${version}) on :${port}`);

standaloneViewer({
  version,
  worldPath,
  center: { x: centerX, y: centerY, z: centerZ },
  viewDistance,
  port,
  prefix: '',
});
