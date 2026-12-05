import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { EvaluationResult } from "./EvaluationResult";

describe("EvaluationResult", () => {
  it("does not present an inconclusive run as success and shows why", () => {
    const html = renderToStaticMarkup(
      <EvaluationResult
        evaluation={{
          evaluation_status: "INCONCLUSIVE",
          criteria: [
            {
              criterion_id: "1",
              criterion_code: "AC-01",
              criticality: "MANDATORY",
              result_status: "INCONCLUSIVE",
              reason: "No executable check is declared.",
              model: null,
              evidence_paths: [],
              missing_evidence: ["No executable check is declared for this criterion."],
              deterministic: [],
            },
          ],
        }}
      />,
    );
    expect(html).toContain("Success is not established");
    expect(html).toContain("Missing: No executable check");
    expect(html).not.toContain("badge ok");
  });
});
