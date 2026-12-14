require("./scripts/clinic.cjs");
const { getDefaultConfig } = require('expo/metro-config');

const config = getDefaultConfig(__dirname);
// Локальные SDK и временные проекты не должны попадать в индекс и раздачу Metro.
config.resolver.blockList = [
  ...[config.resolver.blockList].flat(),
  /[\\/]\.expo[\\/](?:apk|b6|gradle|sdk)(?:[\\/]|$)/,
];

// Веб-превью на ПК: /api и /health проксируются на локальный шлюз, чтобы браузер ходил в тот же origin (CORS шлюза не трогаем).
const http = require('http');
const GATEWAY = new URL(process.env.GATEWAY_PROXY_URL || 'http://127.0.0.1:8000');
const PROXIED = /^\/(api\/|health(?:[/?]|$))/;
const enhance = config.server.enhanceMiddleware;
config.server.enhanceMiddleware = (middleware, server) => {
  const next = enhance ? enhance(middleware, server) : middleware;
  return (req, res, fallthrough) => {
    if (!PROXIED.test(req.url)) return next(req, res, fallthrough);
    const upstream = http.request(
      { hostname: GATEWAY.hostname, port: GATEWAY.port, path: req.url, method: req.method,
        headers: { ...req.headers, host: GATEWAY.host } },
      (reply) => {
        res.writeHead(reply.statusCode, reply.headers);
        reply.pipe(res);
      },
    );
    upstream.on('error', () => {
      if (!res.headersSent) res.writeHead(502, { 'content-type': 'application/json' });
      res.end('{"detail":"gateway_unreachable"}');
    });
    req.pipe(upstream);
  };
};

module.exports = config;
