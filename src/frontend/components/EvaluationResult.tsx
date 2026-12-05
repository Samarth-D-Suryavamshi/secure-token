export type CriterionResult = {
  criterion_id: string;
  criterion_code: string;
  criticality: string;
  result_status: string;
  reason: string;
  model: string | null;
  evidence_paths: string[];
  missing_evidence: string[];
  deterministic: { status: string; reason: string; exit_code?: number | null }[];
};

export type Evaluation = { evaluation_status: string; criteria: CriterionResult[] };

const badge = (status: string) => (status === "PASS" ? "badge ok" : "badge warn");

const SUMMARY: Record<string, string> = {
  PASS: "All mandatory and critical criteria passed their checks.",
  FAIL: "At least one mandatory or critical criterion failed.",
  INCONCLUSIVE: "Success is not established: required evidence is missing or uncertain.",
  NOT_ASSESSED: "The task was not assessed.",
};

export function EvaluationResult({ evaluation }: { evaluation: Evaluation }) {
  return (
    <div className="sub-item">
      <strong>Post-snapshot evaluation</strong>
      <span className={badge(evaluation.evaluation_status)}>Evaluation: {evaluation.evaluation_status}</span>
      <span>{SUMMARY[evaluation.evaluation_status] ?? "Unknown evaluation status."}</span>
      {evaluation.criteria.map((item) => (
        <div key={item.criterion_id} className="sub-item">
          <div className="card-header">
            <span>
              {item.criterion_code} · {item.criticality}
            </span>
            <span className={badge(item.result_status)}>{item.result_status}</span>
          </div>
          <span>{item.reason}</span>
          {item.deterministic.map((check, index) => (
            <span key={index}>
              Check {check.status}
              {check.exit_code != null && ` (exit code ${check.exit_code})`}: {check.reason}
            </span>
          ))}
          {item.missing_evidence.map((missing) => (
            <span key={missing}>Missing: {missing}</span>
          ))}
          {item.evidence_paths.length > 0 && <span>Evidence: {item.evidence_paths.join(", ")}</span>}
          {item.model && <span>Advisory model: {item.model}</span>}
        </div>
      ))}
    </div>
  );
}
