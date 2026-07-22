import type { ReactNode } from "react";

import { RoleGuard } from "../../components/role-guard";

export default function ReviewerLayout({ children }: { children: ReactNode }) {
  return <RoleGuard role="reviewer">{children}</RoleGuard>;
}
