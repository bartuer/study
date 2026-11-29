export function percentile(values, fraction) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.ceil(sorted.length * fraction) - 1];
}

export function tokens(text, characters = false) {
  const normalized = text.normalize("NFKC").toLowerCase()
    .replace(/[^\p{L}\p{N}\s]/gu, "").trim();
  return characters ? Array.from(normalized.replace(/\s/gu, "")) : normalized.split(/\s+/u).filter(Boolean);
}

export function distance(reference, actual) {
  let row = Array.from({ length: actual.length + 1 }, (_, i) => i);
  for (let i = 1; i <= reference.length; i++) {
    const next = [i];
    for (let j = 1; j <= actual.length; j++) {
      next[j] = Math.min(next[j - 1] + 1, row[j] + 1,
        row[j - 1] + (reference[i - 1] === actual[j - 1] ? 0 : 1));
    }
    row = next;
  }
  return row[actual.length];
}

export function errorRate(pairs, characters = false) {
  let errors = 0, units = 0;
  for (const [expected, actual] of pairs) {
    const reference = tokens(expected, characters);
    units += reference.length;
    errors += distance(reference, tokens(actual, characters));
  }
  return { errors, units, rate: units ? errors / units : null };
}

export function validateSet(value) {
  if (!Array.isArray(value) || value.length !== 20 ||
      value.some(item => !item || typeof item.text !== "string" || !tokens(item.text).length ||
        (item.file !== undefined && typeof item.file !== "string"))) {
    throw new Error("Reference JSON must contain exactly 20 nonempty text entries.");
  }
  return value;
}

export function summarize(samples, task) {
  const steady = samples.slice(1);
  return {
    samples: samples.length,
    steady_samples: steady.length,
    p50_ms: percentile(steady.map(sample => sample.latency), 0.5),
    p95_ms: percentile(steady.map(sample => sample.latency), 0.95),
    wer: task === "asr" ? errorRate(samples.map(sample => [sample.expected, sample.actual])) : null,
    cer: null
  };
}
