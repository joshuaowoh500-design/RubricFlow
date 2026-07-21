import type { Organization } from "@rubricflow/types";

export function OrganizationSelector({
  organizations,
  value,
  onChange,
}: {
  organizations: Organization[];
  value: string;
  onChange: (organizationId: string) => void;
}) {
  return (
    <label className="block text-sm font-medium text-slate-300">
      Organization
      <select
        aria-label="Organization"
        className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-slate-100"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        <option value="">Select an organization</option>
        {organizations.map((organization) => (
          <option key={organization.id} value={organization.id}>
            {organization.name}
          </option>
        ))}
      </select>
    </label>
  );
}
