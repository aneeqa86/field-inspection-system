// Condition scoring for water asset inspections. Demo data / illustrative rules.
//
// ONE file, three users:
//   1. The Survey123 crew form calls it: pulldata("@javascript", "condition_score.js", "conditionScore", ...)
//   2. tests/condition-score.test.ts loads this exact file and checks every rule.
//   3. The webhook function loads a byte-identical copy (functions/src/scoring/condition_score.cjs, kept in sync by
//      `node scripts/sync-scoring.mjs`, checked by a test) to recompute the score server-side, so a record
//      submitted straight to the REST endpoint cannot fake its own result.
//
// Survey123 rules (doc.esri.com, "pulldata("@javascript")"): plain functions, no DOM, no network, no async,
// arguments arrive as strings and empty values may be undefined or null. Plain ES5 for the widest support.
//
// Rules:
//   severity score  = 1 when no defects, else worst severity rank + 1 (LOW 2, MEDIUM 3, HIGH 4, CRITICAL 5)
//   base            = max(observed condition, severity score)
//   +1 (max 5)      when two or more HIGH/CRITICAL defects were found
//   +1 (max 5)      when the asset is 50 years or older and the base is already 3 or worse
//   result          = FAIL when score >= 4 or any CRITICAL defect, else PASS
//   priority        = P1 for score 5 or any CRITICAL defect, P2 for 4, P3 for 3, P4 otherwise

function toInt(value, fallback) {
  if (value === undefined || value === null || value === '') return fallback;
  var n = parseInt(value, 10);
  return isNaN(n) ? fallback : n;
}

function clamp(n, lo, hi) {
  return n < lo ? lo : (n > hi ? hi : n);
}

/** Returns 1-5, or '' while the observed condition has not been answered. */
function conditionScore(observed, maxSeverityRank, highDefectCount, ageYears) {
  var o = toInt(observed, 0);
  if (o < 1 || o > 5) return '';
  var sev = clamp(toInt(maxSeverityRank, 0), 0, 4);
  var high = toInt(highDefectCount, 0);
  var age = toInt(ageYears, -1);
  var sevScore = sev === 0 ? 1 : sev + 1;
  var score = o > sevScore ? o : sevScore;
  if (high >= 2 && score < 5) score = score + 1;
  if (age >= 50 && score >= 3 && score < 5) score = score + 1;
  return score;
}

/** 'PASS', 'FAIL', or '' while unscored. */
function inspectionResult(score, maxSeverityRank) {
  var s = toInt(score, 0);
  if (s < 1) return '';
  return (s >= 4 || toInt(maxSeverityRank, 0) >= 4) ? 'FAIL' : 'PASS';
}

/** App 2 Priority domain code for the work order a result would raise. */
function workOrderPriority(score, maxSeverityRank) {
  var s = toInt(score, 0);
  if (s >= 5 || toInt(maxSeverityRank, 0) >= 4) return 'P1';
  if (s === 4) return 'P2';
  if (s === 3) return 'P3';
  return 'P4';
}

/** Short English explanation shown on the form's score note (the form translates the surrounding label). */
function scoreExplanation(observed, maxSeverityRank, highDefectCount, ageYears) {
  var score = conditionScore(observed, maxSeverityRank, highDefectCount, ageYears);
  if (score === '') return '';
  var parts = ['observed ' + toInt(observed, 0)];
  var sev = clamp(toInt(maxSeverityRank, 0), 0, 4);
  if (sev > 0) parts.push('worst defect ' + ['', 'low', 'medium', 'high', 'critical'][sev]);
  if (toInt(highDefectCount, 0) >= 2) parts.push(toInt(highDefectCount, 0) + ' high defects (+1)');
  if (toInt(ageYears, -1) >= 50) parts.push('age ' + toInt(ageYears, -1) + ' years');
  return parts.join(', ');
}

// CommonJS export for Node (tests and the function). Survey123 has no `module`, so this line is inert there.
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { conditionScore: conditionScore, inspectionResult: inspectionResult, workOrderPriority: workOrderPriority, scoreExplanation: scoreExplanation };
}
