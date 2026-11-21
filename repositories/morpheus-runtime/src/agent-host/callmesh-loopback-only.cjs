// Preload for the supported credential-isolated CallMesh local operator.
const net=require('node:net');
const {syncBuiltinESMExports}=require('node:module');
const allowed=new Set(['127.0.0.1','::1','localhost','[::1]']);
const denied=()=>Object.assign(new Error('CallMesh operator permits loopback TCP only'),{code:'callmesh_loopback_only'});
const connect=net.Socket.prototype.connect;
net.Socket.prototype.connect=function(...args){
 const input=Array.isArray(args[0])?args[0][0]:args[0];
 const host=typeof input==='object'?(input.host??input.hostname??'localhost'):(typeof args[1]==='string'?args[1]:'localhost');
 if((typeof input==='object'&&input.path)||!allowed.has(host))throw denied();
 return Reflect.apply(connect,this,args);
};
const listen=net.Server.prototype.listen;
net.Server.prototype.listen=function(...args){
 const input=args[0];
 const host=typeof input==='object'?input.host:(typeof args[1]==='string'?args[1]:undefined);
 if((typeof input==='object'&&input.path)||!allowed.has(host))throw denied();
 return Reflect.apply(listen,this,args);
};
syncBuiltinESMExports();
