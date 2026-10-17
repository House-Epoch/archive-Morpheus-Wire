import {SPECIFICATION,CONFIG,requireThat,freezeDeep,digest,auditSpecification} from './schema.js';
// Registration is deliberately gated. A successful unit suite is not evidence
// of provider accuracy, canonical persistence, or resolution of spec conflicts.
export function readinessGate(evidence){
 const reasons=[];const audit=auditSpecification();
 if(!audit.fully_consistent)reasons.push('AUTHORITATIVE_SPEC_INTERNAL_CONFLICTS');
 if(evidence?.specification_sha256!==SPECIFICATION.source_sha256)reasons.push('SPEC_VERSION_NOT_VALIDATED');
 for(const field of ['contracts_passed','live_pregraph_accuracy_passed','host_semantic_roundtrip_passed',
   'canonical_graph_roundtrip_passed','recovery_passed','native_spatial_compiler_passed'])if(evidence?.[field]!==true)reasons.push(field.toUpperCase());
 return freezeDeep({ready:reasons.length===0,reasons,specification_sha256:SPECIFICATION.source_sha256,production_mutated:false});
}
export function prepareMcpIntegration({enabled=false,validation,canonicalWriter}={}){
 const readiness=readinessGate(validation);
 if(!enabled)return freezeDeep({registered:false,reason:'DISABLED_UNTIL_VALIDATION',readiness,tools:[]});
 requireThat(readiness.ready,'MCP_PROMOTION_BLOCKED',readiness);
 requireThat(typeof canonicalWriter==='function','CANONICAL_WRITER_REQUIRED');
 // This branch does not register into src/service.js or duplicate its writer.
 // Once the authoritative conflicts are resolved, adapt this validated contract
 // through the existing scoped gateway, not a separate graph database.
 return freezeDeep({registered:false,reason:'EXISTING_GATEWAY_BINDING_REQUIRED',readiness,tools:[]});
}
