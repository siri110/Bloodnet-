export const GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"];
export const COMPONENTS = [
  { value: "whole_blood", label: "Whole Blood" },
  { value: "prbc", label: "PRBC" },
  { value: "platelets", label: "Platelets" },
  { value: "plasma", label: "Plasma" },
];

export function componentLabel(value: string) {
  return COMPONENTS.find((c) => c.value === value)?.label || value;
}

export function statusLabel(value: string) {
  return value.replaceAll("_", " ");
}

export function classColor(value: string) {
  if (value.includes("critical")) return "text-red-700 bg-red-50 border-red-200";
  if (value.includes("low") || value.includes("shortage")) return "text-red-700 bg-red-50 border-red-100";
  if (value.includes("expir")) return "text-amber-700 bg-amber-50 border-amber-200";
  if (value.includes("surplus")) return "text-sky-800 bg-sky-50 border-sky-200";
  return "text-emerald-700 bg-emerald-50 border-emerald-200";
}
