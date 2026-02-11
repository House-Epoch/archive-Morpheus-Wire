import { fetchAPI } from "./utils";

export interface AdminStatus {
  is_admin: boolean;
  role: string;
}

export async function checkAdminStatus(): Promise<AdminStatus> {
  try {
    return await fetchAPI<AdminStatus>("/api/admin/check");
  } catch {
    return { is_admin: false, role: "" };
  }
}
