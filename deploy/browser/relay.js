#!/usr/bin/env node
// Docker only (compose.browser.yaml): the one way from the API and worker to the agent browser. It passes TCP from
// LISTEN_HOST:PORT (an address on the internal `browser-control` network, where only api, worker and this relay are) to
// TARGET_HOST:PORT (the browser's MCP endpoint on the internal `browser` network), so the browser shares no network
// with the API or worker. Bytes pass unchanged: the Host header stays the relay's name, which server.js accepts.
//
//   node relay.js LISTEN_HOST:PORT TARGET_HOST:PORT
//
// LISTEN_HOST is resolved once at start and only its address is listened on, so nothing answers on the relay's
// browser-network side. The relay reads no secret and logs no connection.
'use strict';

const dns = require('dns');
const net = require('net');

const HOST_PORT = /^([a-z0-9](?:[a-z0-9.-]*[a-z0-9])?):([0-9]{1,5})$/;
const MAX_CONNECTIONS = 64;
const [listenArg, targetArg] = process.argv.slice(2);
const listen = HOST_PORT.exec(listenArg || '');
const target = HOST_PORT.exec(targetArg || '');
if (!listen || !target || process.argv.length !== 4 || ![listen[2], target[2]].every((p) => Number(p) >= 1 && Number(p) <= 65535)) {
  console.error('Usage: node relay.js LISTEN_HOST:PORT TARGET_HOST:PORT');
  process.exit(2);
}

const server = net.createServer((client) => {
  const upstream = net.connect({ host: target[1], port: Number(target[2]) });
  const close = () => { client.destroy(); upstream.destroy(); };
  for (const socket of [client, upstream]) {
    socket.on('error', close);
    socket.on('close', close);
  }
  client.pipe(upstream);
  upstream.pipe(client);
});
server.maxConnections = MAX_CONNECTIONS;

dns.lookup(listen[1], { family: 4 }, (error, address) => {
  if (error) {
    console.error(`Browser relay: cannot resolve ${listen[1]} (${error.code})`);
    process.exit(1);
  }
  server.listen(Number(listen[2]), address, () => {
    console.log(`Browser relay: ${address}:${listen[2]} -> ${target[1]}:${target[2]}`);
  });
});
server.on('error', (error) => {
  console.error(`Browser relay: ${error.message}`);
  process.exit(1);
});
process.on('SIGTERM', () => process.exit(0));
process.on('SIGINT', () => process.exit(0));
