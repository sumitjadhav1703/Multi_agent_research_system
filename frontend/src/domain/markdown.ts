export function linkCitations(markdown: string, ids: readonly string[]): string {
  const unique = [...new Set(ids.filter((id) => id.length > 0))].sort((left, right) => right.length - left.length);
  // Normalize previously linked IDs before converting plain IDs to links.
  let output = markdown.replace(/\[([a-zA-Z0-9_-]+)\]\(#cite-\1\)/g, "$1");
  for (const id of unique) {
    const escaped = id.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const pattern = new RegExp(`(^|[^\\w-])(${escaped})(?=$|[^\\w-])`, "g");
    output = output.replace(pattern, (_match, prefix: string, found: string) => {
      return `${prefix}[${found}](#cite-${encodeURIComponent(found)})`;
    });
  }
  return output;
}
