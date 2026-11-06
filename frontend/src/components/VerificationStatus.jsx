/** An answer's verification status (app/intelligence/validator.py), with why. Only sent when AI_ENGINE=on. */
export default function VerificationStatus({ v }) {
  if (!v?.status) return null;
  return (
    <p className={`verify-status s-${v.status.split(" ")[0].toLowerCase()}`} role="note">
      <b>{v.status}</b>{v.reasons?.length > 0 && <span>{v.reasons.join(" · ")}</span>}
    </p>
  );
}
