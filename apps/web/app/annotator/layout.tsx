import type { ReactNode } from "react";

import { RoleGuard } from "../../components/role-guard";

export default function AnnotatorLayout({ children }: { children: ReactNode }) {
  return <RoleGuard role="annotator">{children}</RoleGuard>;
}
