export type Comparison = { firstLine:number; rows: {number:number; baseline?:string; failing?:string; changed:boolean}[] } | null;

export function RunComparison({ comparison }: { comparison: Comparison }) {
  if (!comparison) return <p>No differences between the redacted runs.</p>;
  return (
    <div className="flow compact">
      <p>First change at line {comparison.firstLine}</p>
      <div className="comparison-scroll" tabIndex={0} role="region" aria-label="Baseline and failing log comparison">
        <table className="comparison-table">
          <thead><tr><th scope="col">Line</th><th scope="col">Baseline</th><th scope="col">Failing</th></tr></thead>
          <tbody>
            {comparison.rows.map((line) => (
              <tr className={line.changed ? "first-change" : undefined} key={line.number}>
                <th scope="row">{line.number}{line.changed && <span> · First change</span>}</th>
                <td><code>{line.baseline ?? "—"}</code></td>
                <td><code>{line.failing ?? "—"}</code></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
