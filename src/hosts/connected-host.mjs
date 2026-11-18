import {createRuntimeClient} from './sdk.mjs';

export function createConnectedDispatcher({baseUrl='http://127.0.0.1:3106',token=null,fetchImpl=fetch}={}) {
  const url=new URL(baseUrl);
  const local=['127.0.0.1','[::1]','localhost'].includes(url.hostname);
  if (url.username || url.password || url.search || url.hash || (url.protocol!=='https:' && !(local && url.protocol==='http:'))) {
    throw new Error('Runtime URL must be HTTPS or loopback HTTP');
  }
  const client=createRuntimeClient({baseUrl:url.href,authContext:token ? {bearerToken:token} : {},fetchImpl});
  return {
    transport: 'http',
    dispatch(command) {
      return client.dispatch(command.operation,command.payload,{
        projectId:command.projectId, requestId:command.requestId, contractVersion:command.contractVersion,
        expectedRevision:command.expectedRevision,readSet:command.readSet,limits:command.limits,
      });
    },
  };
}
