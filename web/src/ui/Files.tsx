import { useState } from "react";
import type { FileView, SkillInfo } from "../types";
import type { WorkspaceAdapter } from "../adapter";
import { downloadBlob, humanSize, SMALL_LIMIT_MB } from "../helpers";
import { Empty, ErrorNote } from "./common";

const BACKEND_LABEL: Record<string, string> = {
  repo: "In repo",
  release: "GitHub Release",
  huggingface: "Hugging Face",
};

export function Files({
  files,
  skills,
  adapter,
  onChanged,
}: {
  files: FileView[];
  skills: SkillInfo[];
  adapter: WorkspaceAdapter;
  onChanged: () => Promise<void>;
}) {
  const readOnly = adapter.mode === "demo";
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [showText, setShowText] = useState(false);
  const [textName, setTextName] = useState("notes.md");
  const [textBody, setTextBody] = useState("");
  const [skillName, setSkillName] = useState("");
  const [skillDesc, setSkillDesc] = useState("");
  const [skillBody, setSkillBody] = useState("");

  const upload = async (file: File | undefined) => {
    if (!file) return;
    setError("");
    setBusy(`up:${file.name}`);
    try {
      await adapter.uploadFile(file.name, file);
      await onChanged();
    } catch (err: any) {
      setError(err?.message || "Upload failed.");
    } finally {
      setBusy("");
    }
  };

  const download = async (f: FileView) => {
    setError("");
    setBusy(`dl:${f.name}`);
    try {
      const entry = f.entry || { name: f.name, backend: "repo" as const, path: f.path, size: f.size };
      const blob = await adapter.download(entry);
      downloadBlob(blob, f.name);
    } catch (err: any) {
      setError(err?.message || "Download failed.");
      if (f.entry?.url) window.open(f.entry.url, "_blank", "noreferrer");
    } finally {
      setBusy("");
    }
  };

  const remove = async (f: FileView) => {
    if (!window.confirm(`Delete ${f.name} from the workspace?`)) return;
    setError("");
    setBusy(`del:${f.name}`);
    try {
      await adapter.deleteFile(f.name);
      await onChanged();
    } catch (err: any) {
      setError(err?.message || "Delete failed.");
    } finally {
      setBusy("");
    }
  };

  const saveText = async () => {
    if (!textName.trim() || !textBody.trim()) {
      setError("Give the text file a name and some content.");
      return;
    }
    setError("");
    setBusy("text");
    try {
      await adapter.saveTextFile(textName.trim(), textBody);
      setTextBody("");
      setShowText(false);
      await onChanged();
    } catch (err: any) {
      setError(err?.message || "Could not save the text file.");
    } finally {
      setBusy("");
    }
  };

  const saveSkill = async () => {
    if (!skillName.trim() || !skillBody.trim()) {
      setError("A skill needs a name and a SKILL.md body.");
      return;
    }
    setError("");
    setBusy("skill");
    try {
      await adapter.saveSkill(skillName.trim(), skillDesc.trim(), skillBody);
      setSkillName("");
      setSkillDesc("");
      setSkillBody("");
      await onChanged();
    } catch (err: any) {
      setError(err?.message || "Could not save the skill.");
    } finally {
      setBusy("");
    }
  };

  return (
    <div className="stack">
      <ErrorNote message={error} onClose={() => setError("")} />

      <div className="section-head">
        <div>
          <h2>Files</h2>
          <div className="muted small">
            Context files for your jobs (briefs, style guides, reference notes). Workers read them from <code>files/</code>.
          </div>
        </div>
        <div className="row">
          <button className="btn btn-small" disabled={readOnly} onClick={() => setShowText((v) => !v)}>
            {showText ? "Close editor" : "Write text file"}
          </button>
          <label className="btn btn-small btn-primary" style={{ cursor: readOnly ? "not-allowed" : "pointer", opacity: readOnly ? 0.5 : 1 }}>
            {busy.startsWith("up:") ? "Uploading..." : "Upload file"}
            <input
              type="file"
              style={{ display: "none" }}
              disabled={readOnly}
              onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = "";
                upload(f);
              }}
            />
          </label>
        </div>
      </div>

      <div className="aside">
        Files up to {SMALL_LIMIT_MB} MB go straight into the repo. Bigger files are uploaded to GitHub Releases (tag{" "}
        <code>artifacts</code>) as \(\le\) 2 GB assets and listed here with a small pointer in <code>files/.links/</code>. Very big
        files: upload them with the worker or the CLI (<code>hivegpu upload</code>), which can use Hugging Face too.
      </div>

      {showText && (
        <div className="card stack">
          <div className="field">
            <label htmlFor="textname">File name</label>
            <input id="textname" className="input" value={textName} onChange={(e) => setTextName(e.target.value)} placeholder="brief.md" />
          </div>
          <div className="field">
            <label htmlFor="textbody">Content</label>
            <textarea id="textbody" className="textarea" value={textBody} onChange={(e) => setTextBody(e.target.value)} placeholder="Write the brief or notes here..." />
          </div>
          <div className="row">
            <button className="btn btn-primary" disabled={readOnly || busy === "text"} onClick={saveText}>
              {busy === "text" ? "Saving..." : "Save to files/"}
            </button>
          </div>
        </div>
      )}

      {files.length === 0 ? (
        <Empty>No files yet. Upload a brief or write a text file above.</Empty>
      ) : (
        <div className="stack-xs">
          {files.map((f) => {
            const base = f.entry ? `${f.entry.backend}:${f.entry.asset || f.entry.url || f.name}` : `repo:${f.path || f.name}`;
            return (
              <div key={base} className="file-row">
                <div className="file-main">
                  <div className="file-name">{f.name}</div>
                  <div className="muted small">
                    <span className="chip">{BACKEND_LABEL[f.backend] || f.backend}</span> {humanSize(f.size)}
                    {f.name.match(/\.(mp4|mov|webm|mkv|wav|mp3|zip|pt|bin|safetensors)$/i) ? " - workers can read it as a reference" : ""}
                  </div>
                  {f.entry?.note && <div className="muted small">{f.entry.note}</div>}
                </div>
                <div className="file-side">
                  <button className="btn btn-small" disabled={busy === `dl:${f.name}` || readOnly} onClick={() => download(f)}>
                    {busy === `dl:${f.name}` ? "Downloading..." : "Download"}
                  </button>
                  <button className="btn btn-small btn-danger" disabled={readOnly || busy === `del:${f.name}`} onClick={() => remove(f)}>
                    Delete
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <div className="section-head" style={{ marginTop: 8 }}>
        <div>
          <h2>Skills</h2>
          <div className="muted small">
            A skill is a folder in <code>skills/&lt;name&gt;/</code> with a <code>SKILL.md</code> (front matter + steps).
          </div>
        </div>
      </div>

      {skills.length === 0 ? (
        <Empty>No skills yet. Create one below, or copy a SKILL.md from the public repo docs.</Empty>
      ) : (
        <div className="grid-2">
          {skills.map((s) => (
            <div key={s.name} className="card skill-card">
              <div className="skill-head">
                <span className="skill-name">{s.name}</span>
                {s.meta.renderer && <span className="chip">renderer: {String(s.meta.renderer)}</span>}
                {s.meta.width && s.meta.height && <span className="chip">{s.meta.width}x{s.meta.height}</span>}
                {s.meta.fps && <span className="chip">{s.meta.fps} fps</span>}
              </div>
              <div className="muted small">{s.description}</div>
              <div className="muted small">Files: {s.files.join(", ") || "none"}</div>
              <details>
                <summary className="muted small" style={{ cursor: "pointer" }}>View SKILL.md</summary>
                <pre className="skill-body">{s.readme || "Empty file"}</pre>
              </details>
            </div>
          ))}
        </div>
      )}

      <div className="card stack">
        <h3>New skill</h3>
        <div className="grid-2">
          <div className="field">
            <label htmlFor="skillname">Skill name</label>
            <input id="skillname" className="input" value={skillName} onChange={(e) => setSkillName(e.target.value)} placeholder="my_story_skill" disabled={readOnly} />
          </div>
          <div className="field">
            <label htmlFor="skilldesc">One-line description</label>
            <input id="skilldesc" className="input" value={skillDesc} onChange={(e) => setSkillDesc(e.target.value)} placeholder="What this skill makes" disabled={readOnly} />
          </div>
        </div>
        <div className="field">
          <label htmlFor="skillbody">SKILL.md body (optional front matter first: name, description, renderer, fps, width, height, per_scene_seconds, max_scenes)</label>
          <textarea id="skillbody" className="textarea" style={{ minHeight: 130 }} value={skillBody} onChange={(e) => setSkillBody(e.target.value)} placeholder={"---\nrenderer: story_cards\nfps: 24\nwidth: 1280\nheight: 720\n---\n\n# My skill\n\nSteps the worker follows..."} disabled={readOnly} />
        </div>
        <div className="row">
          <button className="btn btn-primary" disabled={readOnly || busy === "skill"} onClick={saveSkill}>
            {busy === "skill" ? "Saving..." : "Save skill"}
          </button>
          {readOnly && <span className="muted small">Read-only in demo mode.</span>}
        </div>
      </div>
    </div>
  );
}
