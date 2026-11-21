import { type NodeMedia } from './types.ts';
export interface CastLook {
    differences?: string | null;
    time_points?: string[];
    confirmed?: boolean;
}
export interface CastIdentity {
    name?: string | null;
    age?: string | number | null;
    is_base?: boolean;
    sheet_media_id?: string | null;
    icon_media_id?: string | null;
    states?: CastLook[];
}
export declare function castLooksHtml(identities: unknown, media?: NodeMedia[], tpNumber?: (id: string) => number | null): string;
export declare function hiddenProp(key: string, value: unknown): boolean;
