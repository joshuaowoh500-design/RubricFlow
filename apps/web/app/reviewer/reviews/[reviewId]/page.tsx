"use client";

import { useParams } from "next/navigation";

import { DashboardShell } from "../../../../components/dashboard-shell";
import { ReviewDetailView } from "../../../../components/review-detail";

export default function ReviewPage() {
  const reviewId = useParams<{ reviewId: string }>().reviewId;
  return <DashboardShell breadcrumbs={[{ label: "Review queue", href: "/reviewer" }, { label: "Current review" }]} title="Review evaluation"><ReviewDetailView reviewId={reviewId} /></DashboardShell>;
}
