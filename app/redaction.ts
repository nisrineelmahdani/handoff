export const redactionPlaceholder = /\[(?:INTERNAL_HOST|MANUALLY_REDACTED|REDACTED_(?:TOKEN|KEY|EMAIL|IP))\]/g;

const credential = /(\b(?:x[-_])?(?:api[-_]?key|access[-_]?token|refresh[-_]?token|auth[-_]?token|idempotency[-_]?key|token)\b["']?[ \t]*[:=][ \t]*)(?:"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'|\[(?:MANUALLY_REDACTED|REDACTED_(?:TOKEN|KEY))\]|[^\s,;\]}]+)/gi;
const email = /(?<![a-z0-9.!#$%&'*+/=?^_`{|}~-])(\b(?:e-?mail|user)=)?[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+/gi;
const ipv4 = /(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?!\w|\.\d)/g;
const ipv6 = /(?<![\w:])(?:[a-f\d]{0,4}:){2,}(?:(?:\d{1,3}\.){3}\d{1,3}|[a-f\d]{0,4})(?![\w:])/gi;

export function redactLogs(text: string): string {
  return text
    .replace(
      /^([ \t]*Host:[ \t]*)[a-z0-9.-]+\.internal\.example(?=[: \t\r\n]|$)/gim,
      "$1[INTERNAL_HOST]",
    )
    .replace(
      /(\bAuthorization\b["']?[ \t]*:[ \t]*["']?Bearer[ \t]+)(?!\[(?:REDACTED_TOKEN|MANUALLY_REDACTED)\])[^\s"',;\]}]+/gi,
      "$1[REDACTED_TOKEN]",
    )
    .replace(credential, (match: string, prefix: string) => {
      const value = match.slice(prefix.length);
      const quote = value.startsWith('"') || value.startsWith("'") ? value[0] : "";
      const placeholder = /key\b/i.test(prefix) ? "[REDACTED_KEY]" : "[REDACTED_TOKEN]";
      const unquoted = quote ? value.slice(1, -1) : value;
      return prefix + quote + (unquoted === "[MANUALLY_REDACTED]" ? unquoted : placeholder) + quote;
    })
    .replace(email, "$1[REDACTED_EMAIL]")
    .replace(ipv6, (address) => URL.canParse(`http://[${address}]/`) ? "[REDACTED_IP]" : address)
    .replace(ipv4, (address) =>
      address.split(".").every((part) => Number(part) <= 255) ? "[REDACTED_IP]" : address,
    );
}
