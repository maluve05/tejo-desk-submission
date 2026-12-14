// Renders any untrusted string as a text node only. Line breaks are kept by CSS
// (white-space: pre-wrap), never by parsing HTML or Markdown.
interface Props {
  text: unknown;
  as?: "p" | "span" | "div";
  className?: string;
}

export function PlainText({ text, as: Tag = "p", className }: Props) {
  const value = typeof text === "string" ? text : text == null ? "" : String(text);
  return <Tag className={className ? `plain-text ${className}` : "plain-text"}>{value}</Tag>;
}
