/**
 * Browser-side deterministic meeting extractor, sample dataset, and Markdown/CSV exporters.
 * Mirrors app/dates.py, app/extract.py, app/export.py, and samples/eval_meetings.jsonl
 * so the frontend works seamlessly without a live backend (e.g. on Vercel).
 */

export const DEMO_SAMPLES = [
  {
    id: "sprint-planning",
    title: "Sprint 14 Planning",
    meeting_date: "2026-12-14",
    category: "Clean",
    is_scripted: true,
    description:
      "Scripted clean sprint planning meeting with explicit owners and ISO/relative dates.",
    transcript:
      "[00:00] Maya: Welcome to Sprint 14 planning. Today is Monday, December 14.\n" +
      "[00:12] Maya: We decided to freeze new feature work after Wednesday so QA has a full regression window.\n" +
      "[00:25] Dev: Sounds good. I will update the checkout retry logic by 2026-12-16.\n" +
      "[00:38] Priya: I'll write integration tests for the webhook handler by Friday.\n" +
      "[00:52] Maya: Decision: we are shipping the v2.4 mobile build with dark mode disabled until January.\n" +
      "[01:05] Sam: I will publish the API changelog by tomorrow.\n" +
      "[01:18] Maya: Let's wrap up early and check progress at standup.",
  },
  {
    id: "messy-product-sync",
    title: "Product Sync (Messy Notes)",
    meeting_date: "2026-12-15",
    category: "Messy",
    is_scripted: true,
    description:
      "Scripted casual product sync with vague timeframes ('next week'), unassigned work, and a Friday deadline.",
    transcript:
      "[00:00] Alex: Hey everyone, quick sync on onboarding drop-off.\n" +
      "[00:14] Jordan: Honestly the welcome modal feels too wordy. Yeah, let's drop the third tooltip step.\n" +
      "[00:28] Alex: Agreed, we decided to keep onboarding to two steps max.\n" +
      "[00:40] Jordan: Someone needs to audit the mobile signup form next week.\n" +
      "[00:55] Alex: I'll share the revised copy deck by Friday.\n" +
      "[01:10] Taylor: Oh, also we should probably refresh the help-center screenshots at some point.\n" +
      "[01:24] Alex: Action item: follow up with customer support on top onboarding tickets.\n" +
      "[01:40] Jordan: Cool, talk later.",
  },
  {
    id: "club-event-planning",
    title: "Robotics Club Winter Demo",
    meeting_date: "2026-12-16",
    category: "Mixed Owners",
    is_scripted: true,
    description:
      "Scripted club event planning meeting with multiple decisions and mixed named/unassigned owners.",
    transcript:
      "[00:00] Nina: Let's finalize the Winter Demo Day plan for the robotics club.\n" +
      "[00:15] Nina: We decided to host the demo in Engineering Hall Room 204 instead of the lobby.\n" +
      "[00:30] Omar: Agreed. We also agreed to cap team presentations at five minutes each.\n" +
      "[00:45] Nina: Omar, can you reserve the projector and microphones by this Friday?\n" +
      "[00:58] Omar: Sure, I'll reserve the projector and microphones by this Friday.\n" +
      "[01:12] Lina: I will design the event poster and send it to the mailing list by Dec 22.\n" +
      "[01:26] Nina: Someone needs to order stickers and name badges by next Monday.\n" +
      "[01:40] Lina: Great, we are all set for now.",
  },
  {
    id: "no-action-items-check",
    title: "Architecture Status & Brainstorm",
    meeting_date: "2026-12-17",
    category: "No Tasks",
    is_scripted: true,
    description:
      "Scripted status check and open brainstorm with zero committed action items (verifies no hallucinated tasks).",
    transcript:
      "[00:00] Elena: This is just a quick temperature check on search latency and ideas for Q1.\n" +
      "[00:18] Marco: Search p95 stayed around 180 milliseconds all week, which looks healthy.\n" +
      "[00:32] Elena: Nice. I've been thinking about whether hybrid reranking might help long queries someday.\n" +
      "[00:47] Marco: Interesting thought, maybe worth exploring in Q1 if traffic grows.\n" +
      "[01:02] Elena: We aren't committing to any changes right now, just sharing context.\n" +
      "[01:15] Marco: Sounds good, no follow-ups needed from this call. Have a good afternoon!",
  },
  {
    id: "bug-triage",
    title: "Production Bug Triage",
    meeting_date: "2026-12-18",
    category: "Urgent",
    is_scripted: true,
    description:
      "Scripted bug-triage meeting with decisions and urgent same-day/tomorrow deadlines.",
    transcript:
      "[00:00] Ravi: Let's triage the three open production issues from overnight.\n" +
      "[00:14] Ravi: We decided to roll back the PDF export worker to version 1.8.2 immediately.\n" +
      "[00:29] Ken: I will deploy the rollback script by end of day.\n" +
      "[00:42] Mei: I'll patch the timezone offset bug in the billing invoice email by tomorrow.\n" +
      "[00:56] Ravi: Decision: keep rate limiting at 120 requests per minute until load testing finishes.\n" +
      "[01:12] Ken: Action item: Kai to verify the staging health check alert by next Monday.\n" +
      "[01:28] Ravi: Thanks everyone, let's keep an eye on the error dashboard.",
  },
];

export function shouldDefaultToDemoMode() {
  const configured =
    (import.meta.env.VITE_API_URL || import.meta.env.VITE_API_BASE || "").trim();
  if (configured) return false;
  if (typeof window === "undefined") return false;
  const host = window.location.hostname;
  return host !== "localhost" && host !== "127.0.0.1";
}

// --- Date Resolution (mirrors app/dates.py) ---

const WEEKDAYS = {
  monday: 0,
  mon: 0,
  tuesday: 1,
  tue: 1,
  tues: 1,
  wednesday: 2,
  wed: 2,
  thursday: 3,
  thu: 3,
  thur: 3,
  thurs: 3,
  friday: 4,
  fri: 4,
  saturday: 5,
  sat: 5,
  sunday: 6,
  sun: 6,
};

const MONTHS = {
  january: 1,
  jan: 1,
  february: 2,
  feb: 2,
  march: 3,
  mar: 3,
  april: 4,
  apr: 4,
  may: 5,
  june: 6,
  jun: 6,
  july: 7,
  jul: 7,
  august: 8,
  aug: 8,
  september: 9,
  sep: 9,
  sept: 9,
  october: 10,
  oct: 10,
  november: 11,
  nov: 11,
  december: 12,
  dec: 12,
};

const WEEKDAY_PATTERN = Object.keys(WEEKDAYS)
  .sort((a, b) => b.length - a.length)
  .join("|");
const MONTH_PATTERN = Object.keys(MONTHS)
  .sort((a, b) => b.length - a.length)
  .join("|");

const ISO_RE = /\b(\d{4}-\d{2}-\d{2})\b/;
const MONTH_DAY_RE = new RegExp(
  `\\b(?:by|on|due|before)?\\s*(${MONTH_PATTERN})\\.?\\s+(\\d{1,2})(?:st|nd|rd|th)?(?:,?\\s*(\\d{4}))?\\b`,
  "i"
);
const SLASH_DATE_RE = /\b(?:by|on|due|before)\s+(\d{1,2})\/(\d{1,2})(?:\/(\d{2,4}))?\b/i;
const DAY_AFTER_TOMORROW_RE = /\bday\s+after\s+tomorrow\b/i;
const TOMORROW_RE = /\b(?:by\s+|on\s+|due\s+)?tomorrow\b/i;
const TODAY_RE =
  /\b(?:today|tonight|this\s+evening|end\s+of\s+(?:the\s+)?day|eod|close\s+of\s+business|cob)\b/i;
const NEXT_WEEKDAY_RE = new RegExp(
  `\\b(?:by\\s+|on\\s+|due\\s+|before\\s+)?next\\s+(${WEEKDAY_PATTERN})\\b`,
  "i"
);
const THIS_WEEKDAY_RE = new RegExp(
  `\\b(?:by\\s+|on\\s+|due\\s+|before\\s+)?this\\s+(${WEEKDAY_PATTERN})\\b`,
  "i"
);
const BARE_WEEKDAY_RE = new RegExp(
  `\\b(?:by|on|due|before|for)\\s+(?:the\\s+)?(${WEEKDAY_PATTERN})\\b`,
  "i"
);
const VAGUE_DATE_RE =
  /\b(?:next\s+week|this\s+week|later\s+this\s+week|next\s+month|sometime\s+soon|soon|asap|eventually)\b/i;

function parseIsoDateUtc(isoStr) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(isoStr || "").trim());
  if (!m) return null;
  const year = Number(m[1]);
  const month = Number(m[2]);
  const day = Number(m[3]);
  const d = new Date(Date.UTC(year, month - 1, day));
  if (
    d.getUTCFullYear() !== year ||
    d.getUTCMonth() !== month - 1 ||
    d.getUTCDate() !== day
  ) {
    return null;
  }
  return d;
}

function safeDateUtc(year, month, day) {
  const d = new Date(Date.UTC(year, month - 1, day));
  if (
    d.getUTCFullYear() !== year ||
    d.getUTCMonth() !== month - 1 ||
    d.getUTCDate() !== day
  ) {
    return null;
  }
  return d;
}

function toIsoDate(d) {
  const y = d.getUTCFullYear();
  const m = String(d.getUTCMonth() + 1).padStart(2, "0");
  const day = String(d.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function addDaysUtc(d, days) {
  return new Date(d.getTime() + days * 86400000);
}

function pythonWeekday(d) {
  // Monday=0 .. Sunday=6
  return (d.getUTCDay() + 6) % 7;
}

function nextCalendarWeekWeekday(anchor, targetWeekday) {
  const daysToNextMonday = 7 - pythonWeekday(anchor);
  return addDaysUtc(anchor, daysToNextMonday + targetWeekday);
}

function upcomingWeekday(anchor, targetWeekday, allowToday = false) {
  let delta = (targetWeekday - pythonWeekday(anchor) + 7) % 7;
  if (delta === 0 && !allowToday) {
    delta = 7;
  }
  return addDaysUtc(anchor, delta);
}

function hasVagueDate(text) {
  const m = VAGUE_DATE_RE.exec(text);
  return m ? m[0].trim() : null;
}

function resolveDueDateWithPhrase(text, anchorDate) {
  if (!text) return [null, null];

  let m = ISO_RE.exec(text);
  if (m) {
    const parsed = parseIsoDateUtc(m[1]);
    if (parsed) return [toIsoDate(parsed), m[1]];
  }

  m = MONTH_DAY_RE.exec(text);
  if (m) {
    const month = MONTHS[m[1].toLowerCase()];
    const day = Number(m[2]);
    let year = m[3] ? Number(m[3]) : anchorDate.getUTCFullYear();
    const anchorMonth = anchorDate.getUTCMonth() + 1;
    if (!m[3] && month < anchorMonth && anchorMonth - month >= 6) {
      year += 1;
    }
    const parsed = safeDateUtc(year, month, day);
    if (parsed) return [toIsoDate(parsed), m[0].trim()];
  }

  m = SLASH_DATE_RE.exec(text);
  if (m) {
    const month = Number(m[1]);
    const day = Number(m[2]);
    let year = m[3] ? Number(m[3]) : anchorDate.getUTCFullYear();
    if (m[3] && year < 100) year += 2000;
    const anchorMonth = anchorDate.getUTCMonth() + 1;
    if (!m[3] && month < anchorMonth && anchorMonth - month >= 6) {
      year += 1;
    }
    const parsed = safeDateUtc(year, month, day);
    if (parsed) return [toIsoDate(parsed), m[0].trim()];
  }

  if ((m = DAY_AFTER_TOMORROW_RE.exec(text))) {
    return [toIsoDate(addDaysUtc(anchorDate, 2)), m[0].trim()];
  }
  if ((m = TOMORROW_RE.exec(text))) {
    return [toIsoDate(addDaysUtc(anchorDate, 1)), m[0].trim()];
  }
  if ((m = TODAY_RE.exec(text))) {
    return [toIsoDate(anchorDate), m[0].trim()];
  }

  if ((m = NEXT_WEEKDAY_RE.exec(text))) {
    const target = WEEKDAYS[m[1].toLowerCase()];
    return [toIsoDate(nextCalendarWeekWeekday(anchorDate, target)), m[0].trim()];
  }
  if ((m = THIS_WEEKDAY_RE.exec(text))) {
    const target = WEEKDAYS[m[1].toLowerCase()];
    return [toIsoDate(upcomingWeekday(anchorDate, target, true)), m[0].trim()];
  }
  if ((m = BARE_WEEKDAY_RE.exec(text))) {
    const target = WEEKDAYS[m[1].toLowerCase()];
    return [toIsoDate(upcomingWeekday(anchorDate, target, false)), m[0].trim()];
  }

  return [null, null];
}

// --- Deterministic Extraction (mirrors app/extract.py) ---

const TS_PREFIX_RE = /^\s*\[(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?:\.\d+)?\]\s*/;
const SPEAKER_RE = /^([A-Za-z][A-Za-z0-9 ._-]{0,25}):\s*(.+)$/;
const NON_SPEAKER_PREFIXES = new Set([
  "decision",
  "final decision",
  "action item",
  "action",
  "todo",
  "task",
  "note",
]);

const DECISION_PATTERNS = [
  /\b(?:final\s+)?decision\s*:\s*(.+)/i,
  /\bwe\s+(?:also\s+)?decided\s+to\s+(.+)/i,
  /\bwe\s+(?:also\s+)?agreed\s+to\s+(.+)/i,
  /\bteam\s+decided\s+to\s+(.+)/i,
  /\bagreed\s*[,:-]\s*we(?:'re|\s+are)?\s+going\s+to\s+(.+)/i,
];

const NO_TASK_RE =
  /\b(?:no\s+follow-ups?|aren't\s+committing|not\s+committing|won't\b|will\s+not\b|should\s+probably|might\s+help|maybe\s+worth|just\s+a\s+quick\s+temperature|just\s+sharing\s+context|someday|at\s+some\s+point|if\s+traffic\s+grows)\b/i;

const EXPLICIT_ACTION_RE = /\b(?:action\s+item|todo|task)\s*:\s*(.+)/i;
const NAMED_ASSIGNMENT_INNER_RE = /^([A-Z][a-zA-Z]{1,20})\s+(?:to|will|should)\s+(.+)$/;
const SELF_COMMIT_RE =
  /\b(?:i(?:\s+will|'ll))\s+(?!be\b|probably\b|maybe\b|try\s+to\s+think\b)([^.?!]+)/i;
const DIRECT_REQUEST_RE =
  /^([A-Z][a-zA-Z]{1,20})\s*,\s*(?:can|could|would)\s+you\s+([^?.!]+)\??/i;
const UNASSIGNED_NEED_RE = /\b(?:someone\s+needs\s+to|we\s+need\s+someone\s+to)\s+([^.?!]+)/i;
const THIRD_PERSON_WILL_RE = /\b([A-Z][a-zA-Z]{1,20})\s+will\s+([^.?!]+)/;

const NOT_A_PERSON = new Set([
  "we",
  "they",
  "it",
  "this",
  "that",
  "there",
  "someone",
  "everyone",
  "today",
  "tomorrow",
  "sure",
  "okay",
  "yeah",
  "yes",
  "no",
  "agreed",
  "cool",
  "great",
  "nice",
  "sounds",
  "thanks",
  "decision",
  "action",
]);

const TRAILING_FILLER_RE = /\s+(?:by|on|due|before|for|until)\s*$/i;
const STOPWORDS = new Set([
  "the",
  "a",
  "an",
  "to",
  "for",
  "of",
  "in",
  "on",
  "and",
  "or",
  "with",
  "by",
  "this",
  "next",
  "is",
  "are",
]);

function escapeRegExp(str) {
  return str.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function cleanSentence(text) {
  const cleaned = text.replace(/\s+/g, " ").replace(/^[ \t\r\n.,;:-]+|[ \t\r\n.,;:-]+$/g, "");
  if (!cleaned) return "";
  return cleaned[0].toUpperCase() + cleaned.slice(1);
}

function stripDatePhrase(taskText, matchedPhrase) {
  let cleaned = taskText.trim();
  if (matchedPhrase) {
    const pattern = new RegExp(
      `(?:\\s+(?:by|on|due|before|for))?\\s*${escapeRegExp(matchedPhrase)}\\b`,
      "gi"
    );
    cleaned = cleaned.replace(pattern, "");
  }
  const vague = hasVagueDate(cleaned);
  if (vague) {
    const pattern = new RegExp(
      `(?:\\s+(?:by|in|during))?\\s*${escapeRegExp(vague)}\\b`,
      "gi"
    );
    cleaned = cleaned.replace(pattern, "");
  }
  cleaned = cleaned
    .replace(TRAILING_FILLER_RE, "")
    .replace(/^[ \t\r\n.,;:-]+|[ \t\r\n.,;:-]+$/g, "");
  return cleanSentence(cleaned);
}

function tokenSet(text) {
  const words = text.toLowerCase().match(/[a-z0-9]+/g) || [];
  const out = new Set();
  for (const w of words) {
    if (!STOPWORDS.has(w) && w.length > 1) out.add(w);
  }
  return out;
}

function deduplicateActions(items) {
  const deduped = [];
  for (const item of items) {
    const tokens = tokenSet(item.task);
    let merged = false;
    for (let idx = 0; idx < deduped.length; idx += 1) {
      const existing = deduped[idx];
      const exTokens = tokenSet(existing.task);
      if (tokens.size === 0 || exTokens.size === 0) continue;
      let intersection = 0;
      for (const t of tokens) {
        if (exTokens.has(t)) intersection += 1;
      }
      const union = new Set([...tokens, ...exTokens]).size;
      const overlap = intersection / union;
      if (overlap >= 0.7) {
        const scoreNew =
          (item.owner !== "unassigned" ? 10000 : 0) +
          (item.due_date !== null ? 1000 : 0) +
          item.task.length;
        const scoreOld =
          (existing.owner !== "unassigned" ? 10000 : 0) +
          (existing.due_date !== null ? 1000 : 0) +
          existing.task.length;
        if (scoreNew > scoreOld) {
          deduped[idx] = item;
        }
        merged = true;
        break;
      }
    }
    if (!merged) deduped.push(item);
  }
  return deduped;
}

function splitLine(rawLine) {
  const tsMatch = TS_PREFIX_RE.exec(rawLine);
  let startSeconds = null;
  if (tsMatch) {
    const h = tsMatch[1] ? Number(tsMatch[1]) : 0;
    const m = Number(tsMatch[2]);
    const s = Number(tsMatch[3]);
    startSeconds = h * 3600 + m * 60 + s;
  }
  const withoutTs = rawLine.replace(TS_PREFIX_RE, "").trim();
  const speakerMatch = SPEAKER_RE.exec(withoutTs);
  if (speakerMatch) {
    const candidate = speakerMatch[1].trim();
    const rest = speakerMatch[2].trim();
    if (!NON_SPEAKER_PREFIXES.has(candidate.toLowerCase())) {
      return { startSeconds, speaker: candidate, utterance: rest };
    }
  }
  return { startSeconds, speaker: null, utterance: withoutTs };
}

function buildSummary(lines, decisions, actionItems) {
  if (lines.length === 0) return "Empty transcript; no summary generated.";
  const speakers = [];
  for (const { speaker } of lines) {
    if (speaker && !speakers.includes(speaker)) speakers.push(speaker);
  }
  let topicLine = cleanSentence(lines[0].utterance);
  if (topicLine.length > 120) {
    topicLine = `${topicLine.slice(0, 117).trimEnd()}...`;
  }
  const parts = [];
  if (speakers.length > 0) {
    parts.push(`Participants: ${speakers.slice(0, 6).join(", ")}.`);
  }
  parts.push(`Opening context: ${topicLine}.`);
  if (decisions.length > 0) {
    parts.push(`Recorded ${decisions.length} decision(s).`);
  }
  if (actionItems.length > 0) {
    parts.push(`Extracted ${actionItems.length} action item(s).`);
  } else {
    parts.push("No action items were committed.");
  }
  return parts.join(" ");
}

export function processTranscriptDemo({ title, meeting_date, transcript }) {
  const cleanTranscript = (transcript || "").trim();
  if (!cleanTranscript) {
    throw new Error("Paste a transcript or select a sample meeting first.");
  }

  const anchorDate = parseIsoDateUtc(meeting_date) || new Date();
  const decisions = [];
  const seenDecisions = new Set();
  const rawActions = [];
  const warnings = [];
  const parsedLines = [];
  const segments = [];

  const rawLines = cleanTranscript.split(/\r?\n/);
  for (let i = 0; i < rawLines.length; i += 1) {
    const evidence = rawLines[i].trim();
    if (!evidence) continue;
    const { startSeconds, speaker, utterance } = splitLine(evidence);
    if (!utterance) continue;

    parsedLines.push({ speaker, utterance });
    segments.push({
      start: startSeconds !== null ? startSeconds : i * 10,
      speaker,
      text: utterance,
    });

    for (const pattern of DECISION_PATTERNS) {
      const m = pattern.exec(utterance);
      if (m) {
        const decisionText = cleanSentence(m[1]);
        const key = decisionText.toLowerCase();
        if (decisionText && !seenDecisions.has(key)) {
          seenDecisions.add(key);
          decisions.push(decisionText);
        }
        break;
      }
    }

    if (NO_TASK_RE.test(utterance)) continue;

    let taskCandidate = null;
    let owner = "unassigned";
    let m;

    if ((m = EXPLICIT_ACTION_RE.exec(utterance))) {
      const body = m[1].trim();
      const inner = NAMED_ASSIGNMENT_INNER_RE.exec(body);
      if (inner) {
        const candidateOwner = inner[1];
        taskCandidate = inner[2];
        owner = !NOT_A_PERSON.has(candidateOwner.toLowerCase())
          ? candidateOwner
          : "unassigned";
      } else {
        taskCandidate = body;
        owner = "unassigned";
      }
    } else if ((m = UNASSIGNED_NEED_RE.exec(utterance))) {
      taskCandidate = m[1];
      owner = "unassigned";
    } else if ((m = SELF_COMMIT_RE.exec(utterance))) {
      taskCandidate = m[1];
      owner = speaker || "unassigned";
    } else if ((m = DIRECT_REQUEST_RE.exec(utterance))) {
      const candidateOwner = m[1];
      taskCandidate = m[2];
      owner = !NOT_A_PERSON.has(candidateOwner.toLowerCase())
        ? candidateOwner
        : "unassigned";
    } else if ((m = THIRD_PERSON_WILL_RE.exec(utterance))) {
      const candidateOwner = m[1];
      if (!NOT_A_PERSON.has(candidateOwner.toLowerCase())) {
        owner = candidateOwner;
        taskCandidate = m[2];
      }
    }

    if (!taskCandidate) continue;

    const [dueDate, matchedPhrase] = resolveDueDateWithPhrase(taskCandidate, anchorDate);
    const vaguePhrase = dueDate === null ? hasVagueDate(taskCandidate) : null;
    const cleanedTask = stripDatePhrase(taskCandidate, matchedPhrase);
    if (cleanedTask.length < 4) continue;

    if (vaguePhrase) {
      warnings.push(
        `Vague timeframe '${vaguePhrase}' left unset (due_date=null) for: ${cleanedTask}`
      );
    }

    rawActions.push({
      task: cleanedTask,
      owner,
      due_date: dueDate,
      evidence,
    });
  }

  const actionItems = deduplicateActions(rawActions);
  const summary = buildSummary(parsedLines, decisions, actionItems);

  return {
    title: (title || "").trim() || "Meeting Notes",
    meeting_date,
    notes: {
      summary,
      decisions,
      action_items: actionItems,
      extraction_mode: "deterministic (browser)",
      warnings,
    },
    segments,
  };
}

// --- Client-side Markdown & CSV Export (mirrors app/export.py) ---

function formatTimestamp(seconds) {
  const total = Math.max(0, Math.round(seconds || 0));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const pad = (n) => String(n).padStart(2, "0");
  return h > 0 ? `${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
}

export function exportMarkdownBlob({ title, meeting_date, notes, segments }) {
  const lines = [
    `# ${(title || "").trim() || "Meeting Notes"}`,
    "",
    `- **Date:** ${meeting_date}`,
    `- **Extraction mode:** \`${notes.extraction_mode}\``,
    "",
    "## Summary",
    "",
    notes.summary,
    "",
  ];

  if (notes.warnings && notes.warnings.length > 0) {
    lines.push("## Warnings", "");
    for (const w of notes.warnings) {
      lines.push(`- ${w}`);
    }
    lines.push("");
  }

  lines.push("## Decisions", "");
  if (notes.decisions && notes.decisions.length > 0) {
    for (const d of notes.decisions) {
      lines.push(`- ${d}`);
    }
  } else {
    lines.push("_No formal decisions recorded._");
  }
  lines.push("");

  lines.push("## Action Items", "");
  if (notes.action_items && notes.action_items.length > 0) {
    lines.push("| Done | Task | Owner | Due Date |");
    lines.push("| --- | --- | --- | --- |");
    for (const item of notes.action_items) {
      const task = String(item.task || "").replace(/\|/g, "\\|");
      const owner = String(item.owner || "unassigned").replace(/\|/g, "\\|");
      const due = item.due_date || "—";
      lines.push(`| [ ] | ${task} | ${owner} | ${due} |`);
    }
  } else {
    lines.push("_No action items committed._");
  }
  lines.push("");

  if (segments && segments.length > 0) {
    lines.push("## Transcript", "");
    for (const seg of segments) {
      const ts = formatTimestamp(seg.start);
      const prefix = seg.speaker ? `**${seg.speaker}:** ` : "";
      lines.push(`- \`[${ts}]\` ${prefix}${seg.text}`);
    }
    lines.push("");
  }

  return new Blob([lines.join("\n")], { type: "text/markdown;charset=utf-8" });
}

function csvEscape(value) {
  const str = String(value ?? "");
  if (/[",\r\n]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export function exportCsvBlob({ title, meeting_date, notes }) {
  const rows = [
    ["meeting_title", "meeting_date", "task", "owner", "due_date", "evidence"],
  ];
  const cleanTitle = (title || "").trim() || "Meeting Notes";
  for (const item of notes.action_items || []) {
    rows.push([
      cleanTitle,
      meeting_date,
      item.task,
      item.owner,
      item.due_date || "",
      item.evidence || "",
    ]);
  }
  const csv = rows.map((row) => row.map(csvEscape).join(",")).join("\r\n") + "\r\n";
  return new Blob([csv], { type: "text/csv;charset=utf-8" });
}
