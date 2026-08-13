import type { ReactNode } from "react";

import { RoleGuard } from "../../components/role-guard";

export default function AccountLayout({ children }: { children: ReactNode }) {
  return <RoleGuard>{children}</RoleGuard>;
}
