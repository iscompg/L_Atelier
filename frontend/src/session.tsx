import { createContext, useContext } from "react";
import type { Me, Membership, Role } from "./api/types";

export interface Session { me: Me; current: Membership | null; role: Role | null; refresh: () => Promise<void> }
export const SessionContext = createContext<Session | null>(null);
export function useSession(): Session {
  const value = useContext(SessionContext);
  if (!value) throw new Error("No session");
  return value;
}
export const isManager = (role: Role | null) => role === "owner" || role === "manager";
