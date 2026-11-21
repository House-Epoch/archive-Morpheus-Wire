declare module 'gltf-validator' {
 export function validateBytes(data:Uint8Array,options?:{uri?:string;format?:string;maxIssues?:number;writeTimestamp?:boolean;externalResourceFunction?:(uri:string)=>Promise<Uint8Array>}):Promise<{validatorVersion:string;issues:{numErrors:number;numWarnings:number;messages:{code:string;message:string;pointer?:string}[]};info?:Record<string,unknown>}>;
}
