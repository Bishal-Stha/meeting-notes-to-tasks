import { useEffect, useState } from "react";

const API_BASE = (
  import.meta.env.VITE_API_URL ||
  import.meta.env.VITE_API_BASE ||
  "/api"
).replace(/\/+$/, "");

function formatTimestamp(seconds) {
  const total = Math.max(0, Math.round(seconds || 0));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const pad = (n) => String(n).padStart(2, "0");
  return h > 0 ? `${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
}

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export default function App() {
  const [mode, setMode] = useState("transcript");
  const [samples, setSamples] = useState([]);
  const [title, setTitle] = useState("Sprint 14 Planning");
  const [meetingDate, setMeetingDate] = useState("2026-12-14");
  const [provider, setProvider] = useState("auto");
  const [transcriptInput, setTranscriptInput] = useState("");
  const [audioFile, setAudioFile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);
  const [showTranscript, setShowTranscript] = useState(false);

  useEffect(() => {
    fetch(`${API_BASE}/samples`)
      .then((res) => (res.ok ? res.json() : []))
      .then((data) => {
        setSamples(data);
        if (data.length > 0) {
          setTitle(data[0].title);
          setMeetingDate(data[0].meeting_date);
          setTranscriptInput(data[0].transcript);
        }
      })
      .catch(() => {
        setSamples([]);
      });
  }, []);

  function applySample(sample) {
    setMode("transcript");
    setTitle(sample.title);
    setMeetingDate(sample.meeting_date);
    setTranscriptInput(sample.transcript);
    setError("");
  }

  async function handleProcess(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      let res;
      if (mode === "transcript") {
        if (!transcriptInput.trim()) {
          throw new Error("Paste a transcript or select a sample meeting first.");
        }
        res = await fetch(`${API_BASE}/process/transcript`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            title: title.trim() || "Meeting Notes",
            meeting_date: meetingDate,
            transcript: transcriptInput,
            provider,
          }),
        });
      } else {
        if (!audioFile) {
          throw new Error("Choose an audio file to transcribe.");
        }
        const form = new FormData();
        form.append("file", audioFile);
        form.append("meeting_date", meetingDate);
        form.append("title", title.trim() || audioFile.name);
        form.append("provider", provider);
        res = await fetch(`${API_BASE}/process/audio`, {
          method: "POST",
          body: form,
        });
      }

      const payload = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(payload.detail || `Request failed (${res.status}).`);
      }
      setResult(payload);
    } catch (err) {
      setError(err.message || "Processing failed.");
    } finally {
      setLoading(false);
    }
  }

  function updateActionItem(index, field, value) {
    setResult((prev) => {
      if (!prev) return prev;
      const updated = prev.notes.action_items.map((item, idx) =>
        idx === index ? { ...item, [field]: value === "" && field === "due_date" ? null : value } : item
      );
      return { ...prev, notes: { ...prev.notes, action_items: updated } };
    });
  }

  function addActionItem() {
    setResult((prev) => {
      if (!prev) return prev;
      const next = [
        ...prev.notes.action_items,
        { task: "", owner: "unassigned", due_date: null, evidence: "Added manually" },
      ];
      return { ...prev, notes: { ...prev.notes, action_items: next } };
    });
  }

  function removeActionItem(index) {
    setResult((prev) => {
      if (!prev) return prev;
      const next = prev.notes.action_items.filter((_, idx) => idx !== index);
      return { ...prev, notes: { ...prev.notes, action_items: next } };
    });
  }

  async function handleExport(format) {
    if (!result) return;
    setError("");
    const sanitizedItems = result.notes.action_items
      .filter((item) => item.task.trim().length >= 3)
      .map((item) => ({
        ...item,
        owner: item.owner.trim() || "unassigned",
        due_date: item.due_date || null,
      }));
    const payload = {
      title: result.title,
      meeting_date: result.meeting_date,
      notes: { ...result.notes, action_items: sanitizedItems },
      segments: result.segments,
    };
    try {
      const res = await fetch(`${API_BASE}/export/${format}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        throw new Error(`Export failed (${res.status}).`);
      }
      const blob = await res.blob();
      const ext = format === "markdown" ? "md" : "csv";
      const safeName = (result.title || "meeting-notes").toLowerCase().replace(/[^a-z0-9]+/g, "-");
      downloadBlob(blob, `${safeName}-${result.meeting_date}.${ext}`);
    } catch (err) {
      setError(err.message || "Export failed.");
    }
  }

  return (
    <main className="page">
      <header className="header">
        <div>
          <h1>meeting-notes-to-tasks</h1>
          <p className="subtitle">
            Turn meeting transcripts or local audio into summaries, decisions, and editable tasks.
          </p>
        </div>
        <span className="privacy-pill">Local processing · Audio deleted after use</span>
      </header>

      <section className="card">
        <div className="tabs" role="tablist" aria-label="Input source">
          <button
            type="button"
            role="tab"
            aria-selected={mode === "transcript"}
            className={`tab ${mode === "transcript" ? "active" : ""}`}
            onClick={() => setMode("transcript")}
          >
            Paste Transcript
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "audio"}
            className={`tab ${mode === "audio" ? "active" : ""}`}
            onClick={() => setMode("audio")}
          >
            Upload Audio (Whisper)
          </button>
        </div>

        <form onSubmit={handleProcess}>
          <div className="form-grid">
            <label className="field">
              Meeting title
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g. Sprint 14 Planning"
              />
            </label>
            <label className="field">
              Meeting date (anchors relative dates)
              <input
                type="date"
                value={meetingDate}
                onChange={(e) => setMeetingDate(e.target.value)}
                required
              />
            </label>
            <label className="field">
              Extraction mode
              <select value={provider} onChange={(e) => setProvider(e.target.value)}>
                <option value="auto">Auto (env default)</option>
                <option value="deterministic">Deterministic (offline)</option>
                <option value="ollama">Ollama (local LLM)</option>
                <option value="openai">OpenAI-compatible API</option>
              </select>
            </label>
          </div>

          {mode === "transcript" ? (
            <>
              {samples.length > 0 && (
                <div className="sample-bar">
                  <span style={{ fontSize: "0.82rem", color: "#5a6675" }}>Scripted samples:</span>
                  {samples.map((s) => (
                    <button
                      type="button"
                      key={s.id}
                      className="sample-chip"
                      onClick={() => applySample(s)}
                      title={s.description}
                    >
                      {s.title} ({s.category})
                    </button>
                  ))}
                </div>
              )}
              <textarea
                value={transcriptInput}
                onChange={(e) => setTranscriptInput(e.target.value)}
                placeholder="[00:00] Maya: We decided to ship on Friday.&#10;[00:12] Sam: I will publish the changelog by tomorrow."
              />
            </>
          ) : (
            <div className="audio-box">
              <input
                type="file"
                accept=".wav,.mp3,.m4a,.flac,.ogg,.webm,.mp4,audio/*"
                onChange={(e) => setAudioFile(e.target.files?.[0] || null)}
              />
              <p>
                Uses local <code>faster-whisper</code> when model weights are cached (
                <code>WHISPER_MODEL_DIR</code> or <code>WHISPER_ALLOW_DOWNLOAD=true</code>).
                Uploaded audio is removed immediately after processing.
              </p>
            </div>
          )}

          <div className="actions-row">
            <span style={{ fontSize: "0.82rem", color: "#5a6675" }}>
              Relative phrases like “by Friday” or “tomorrow” resolve against {meetingDate}.
            </span>
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? "Processing…" : "Extract notes & tasks"}
            </button>
          </div>
        </form>
      </section>

      {error && (
        <div className="banner banner-err" role="alert">
          <strong>Could not process meeting:</strong> {error}
        </div>
      )}

      {result && (
        <>
          {result.notes.warnings?.length > 0 && (
            <div className="banner banner-warn" role="status">
              <strong>Notes & warnings</strong>
              <ul>
                {result.notes.warnings.map((w, idx) => (
                  <li key={idx}>{w}</li>
                ))}
              </ul>
            </div>
          )}

          <section className="card">
            <div className="toolbar-between">
              <h2 style={{ margin: 0 }}>{result.title} — Summary</h2>
              <div className="export-bar">
                <button type="button" className="btn" onClick={() => handleExport("markdown")}>
                  Download Markdown
                </button>
                <button type="button" className="btn" onClick={() => handleExport("csv")}>
                  Download CSV
                </button>
              </div>
            </div>
            <div className="meta-row">
              <span>Date: {result.meeting_date}</span>
              <span>Mode: {result.notes.extraction_mode}</span>
              {result.audio_seconds != null && <span>Audio: {result.audio_seconds}s</span>}
              {result.real_time_factor != null && <span>RTF: {result.real_time_factor}x</span>}
              {result.temp_deleted && <span>Temp audio deleted</span>}
            </div>
            <p style={{ margin: 0 }}>{result.notes.summary}</p>
          </section>

          <section className="card">
            <h2>Decisions ({result.notes.decisions.length})</h2>
            {result.notes.decisions.length > 0 ? (
              <ul className="decisions-list">
                {result.notes.decisions.map((decision, idx) => (
                  <li key={idx}>{decision}</li>
                ))}
              </ul>
            ) : (
              <p className="empty-note">No formal decisions recorded.</p>
            )}
          </section>

          <section className="card">
            <div className="toolbar-between">
              <h2 style={{ margin: 0 }}>
                Action Items ({result.notes.action_items.length})
              </h2>
              <button type="button" className="btn" onClick={addActionItem}>
                + Add task
              </button>
            </div>
            {result.notes.action_items.length === 0 ? (
              <p className="empty-note">No action items were committed in this meeting.</p>
            ) : (
              <div className="table-wrap">
                <table className="tasks">
                  <thead>
                    <tr>
                      <th style={{ width: "46%" }}>Task</th>
                      <th style={{ width: "18%" }}>Owner</th>
                      <th style={{ width: "22%" }}>Due Date</th>
                      <th style={{ width: "14%" }} />
                    </tr>
                  </thead>
                  <tbody>
                    {result.notes.action_items.map((item, idx) => (
                      <tr key={idx}>
                        <td>
                          <input
                            type="text"
                            value={item.task}
                            aria-label={`Task ${idx + 1}`}
                            onChange={(e) => updateActionItem(idx, "task", e.target.value)}
                          />
                          {item.evidence && (
                            <span className="evidence">Evidence: {item.evidence}</span>
                          )}
                        </td>
                        <td>
                          <input
                            type="text"
                            value={item.owner}
                            aria-label={`Owner ${idx + 1}`}
                            onChange={(e) => updateActionItem(idx, "owner", e.target.value)}
                          />
                        </td>
                        <td>
                          <input
                            type="date"
                            value={item.due_date || ""}
                            aria-label={`Due date ${idx + 1}`}
                            onChange={(e) => updateActionItem(idx, "due_date", e.target.value)}
                          />
                        </td>
                        <td style={{ textAlign: "right" }}>
                          <button
                            type="button"
                            className="btn btn-danger"
                            onClick={() => removeActionItem(idx)}
                          >
                            Remove
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="card">
            <button
              type="button"
              className="transcript-toggle"
              aria-expanded={showTranscript}
              onClick={() => setShowTranscript((open) => !open)}
            >
              <span>Timestamped Transcript ({result.segments.length} segments)</span>
              <span style={{ fontSize: "0.85rem", color: "#5a6675" }}>
                {showTranscript ? "Hide" : "Show"}
              </span>
            </button>
            {showTranscript && (
              <ul className="transcript-list">
                {result.segments.map((seg, idx) => (
                  <li key={idx}>
                    <span className="ts">[{formatTimestamp(seg.start)}]</span>
                    <span>
                      {seg.speaker ? <strong>{seg.speaker}: </strong> : null}
                      {seg.text}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </main>
  );
}
