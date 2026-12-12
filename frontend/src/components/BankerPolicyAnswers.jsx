import { t } from "../i18n.js";

export default function BankerPolicyAnswers({ answers }) {
  if (!answers?.length) return null;
  return (
    <details className="ba-review ba-policy-review">
      <summary>{t("Credit policy questionnaire")}</summary>
      {answers.map(({ id, label, response, exceptions }) => (
        <div className="ba-policy-answer" key={id}>
          <b>{id}. {t(label)}</b>
          {response && <p>{t("Banker’s response")}: {response}</p>}
          {exceptions && <p>{t("Conditions or exceptions")}: {exceptions}</p>}
        </div>
      ))}
    </details>
  );
}
