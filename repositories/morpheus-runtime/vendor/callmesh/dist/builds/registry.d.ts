import { CallingBuild, ProviderId } from '../types/interaction';
export declare class CallingBuildRegistry {
    private readonly builds;
    constructor(registerDefaults?: boolean);
    register(build: CallingBuild): CallingBuild;
    get(idOrBuild: string | CallingBuild): CallingBuild;
    has(id: string): boolean;
    list(provider?: ProviderId): CallingBuild[];
    loadFromFile(filePath: string): CallingBuild[];
}
//# sourceMappingURL=registry.d.ts.map