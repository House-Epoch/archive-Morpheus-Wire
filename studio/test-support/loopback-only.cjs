// A preload for installed-product tests. It intercepts TCP before DNS or connect.
const net = require('node:net');
const {syncBuiltinESMExports} = require('node:module');
const connect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function(...args) {
  const input = Array.isArray(args[0]) ? args[0][0] : args[0];
  const host = typeof input === 'object' ? input.host ?? input.hostname : args[1];
  if (typeof host === 'string' && !['127.0.0.1', '::1', 'localhost', '[::1]'].includes(host)) {
    throw Object.assign(new Error('Loopback-only test refused an external TCP connection'), {code:'offline_egress_denied'});
  }
  return Reflect.apply(connect, this, args);
};
syncBuiltinESMExports();
