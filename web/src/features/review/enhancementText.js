// Comparing a rewritten recipe line with the line it came from.
//
// The two sides write the same line differently. The pipeline shows the model
// "- 2 unit garlic" and "1. Fry it", and a model copying a line back often
// keeps the marker; typographic dashes and non-breaking spaces survive a round
// trip through a model as well. Comparing raw strings would paint lines as
// changed that nobody touched.
//
// This has to agree with `normalize` in api/app/enhancements.py, which is what
// decided whether the file was accepted in the first place. A browser rule the
// server does not share would paint a diff the server disagrees with.
export function normalize(text) {
  return String(text ?? "")
    .replace(/[\u2010-\u2015\u2212]/g, "-")
    .replace(/[\u00a0\u202f]/g, " ")
    .replace(/^\s*(?:\d+[a-z]?\.|-)\s+/, "")
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .join(" ");
}
