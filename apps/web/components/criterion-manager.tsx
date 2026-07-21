"use client";

import type { CriterionType, RubricCriterion } from "@rubricflow/types";
import { FormEvent, useState } from "react";

import { apiRequest } from "../lib/auth";
import { EmptyState } from "./request-state";

export function CriterionManager({
  projectId,
  rubricId,
  initialCriteria,
}: {
  projectId: string;
  rubricId: string;
  initialCriteria: RubricCriterion[];
}) {
  const [criteria, setCriteria] = useState(initialCriteria);
  const [name, setName] = useState("");
  const [criterionType, setCriterionType] = useState<CriterionType>("numeric_score");
  const [error, setError] = useState("");

  async function add(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) {
      setError("Criterion name is required.");
      return;
    }
    try {
      const criterion = await apiRequest<RubricCriterion>(
        `/admin/projects/${projectId}/rubrics/${rubricId}/criteria`,
        {
          method: "POST",
          body: JSON.stringify({
            name,
            display_order: criteria.length,
            criterion_type: criterionType,
          }),
        },
      );
      setCriteria([...criteria, criterion]);
      setName("");
      setError("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to add criterion.");
    }
  }

  async function move(index: number, offset: number) {
    const destination = index + offset;
    if (destination < 0 || destination >= criteria.length) return;
    const reordered = [...criteria];
    [reordered[index], reordered[destination]] = [reordered[destination], reordered[index]];
    setCriteria(reordered);
    try {
      await apiRequest(`/admin/projects/${projectId}/rubrics/${rubricId}/criteria/reorder`, {
        method: "POST",
        body: JSON.stringify({ criterion_ids: reordered.map((criterion) => criterion.id) }),
      });
    } catch (cause) {
      setCriteria(criteria);
      setError(cause instanceof Error ? cause.message : "Unable to reorder criteria.");
    }
  }

  return (
    <div className="space-y-4">
      {criteria.length ? (
        <ol className="space-y-2">
          {criteria.map((criterion, index) => (
            <li className="flex items-center justify-between rounded-lg border border-slate-800 p-3" key={criterion.id}>
              <span><span className="mr-2 text-slate-500">{index + 1}.</span>{criterion.name}</span>
              <span className="flex gap-2">
                <button aria-label={`Move ${criterion.name} up`} onClick={() => move(index, -1)} type="button">↑</button>
                <button aria-label={`Move ${criterion.name} down`} onClick={() => move(index, 1)} type="button">↓</button>
              </span>
            </li>
          ))}
        </ol>
      ) : (
        <EmptyState title="No criteria" detail="Add the first criterion to this rubric." />
      )}
      <form className="grid gap-3 sm:grid-cols-[1fr_12rem_auto]" onSubmit={add}>
        <input aria-label="Criterion name" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" placeholder="Criterion name" value={name} onChange={(event) => setName(event.target.value)} />
        <select aria-label="Criterion type" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" value={criterionType} onChange={(event) => setCriterionType(event.target.value as CriterionType)}>
          {(["numeric_score", "single_select", "multi_select", "boolean", "text", "rejection_reason"] as CriterionType[]).map((type) => <option key={type}>{type}</option>)}
        </select>
        <button className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950">Add</button>
      </form>
      {error ? <p role="alert" className="text-sm text-rose-300">{error}</p> : null}
    </div>
  );
}
