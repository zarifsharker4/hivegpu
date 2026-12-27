import { useState, type FormEvent } from "react";
import type { JobTemplate, SkillInfo } from "../types";
import type { WorkspaceAdapter } from "../adapter";
import { JOB_KINDS } from "../helpers";
import { ErrorNote } from "./common";

function kindLabel(kind: string): string {
  return JOB_KINDS.find((k) => k.kind === kind)?.label || kind;
}

export function JobForm({
  adapter,
  skills,
  onCreated,
}: {
  adapter: WorkspaceAdapter;
  skills: SkillInfo[];
  onCreated: () => Promise<void>;
}) {
  const readOnly = adapter.mode === "demo";
  const [kind, setKind] = useState("video_render");
  const [title, setTitle] = useState("");
  const [prompt, setPrompt] = useState("");
  const [skill, setSkill] = useState("");
  const [filename, setFilename] = useState("");
  const [duration, setDuration] = useState("");
  const [model, setModel] = useState("Qwen/Qwen2.5-1.5B-Instruct");
  const [port, setPort] = useState("8000");
  const [serveMinutes, setServeMinutes] = useState("45");
  const [tunnel, setTunnel] = useState(true);
  const [mode, setMode] = useState("generate");
  const [inputCode, setInputCode] = useState("");
  const [errorText, setErrorText] = useState("");
  const [context, setContext] = useState("");
  const [language, setLanguage] = useState("python");
  const [outFile, setOutFile] = useState("");
  const [failedJob, setFailedJob] = useState("");
  const [problem, setProblem] = useState("");
  const [chainSuccess, setChainSuccess] = useState("");
  const [chainFailure, setChainFailure] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const defaultSkill = skills.find((s) => s.name.includes("story"))?.name || skills[0]?.name || "story_cards";
  const effSkill = skill || defaultSkill;
  const active = JOB_KINDS.find((k) => k.kind === kind) || JOB_KINDS[0];

  const buildParams = (): Record<string, any> => {
    const dur = parseFloat(duration);
    const durPart = Number.isFinite(dur) && dur > 0 ? { duration_seconds: dur } : {};
    if (kind === "inference") {
      return {
        model: model.trim(),
        port: parseInt(port, 10) || 8000,
        duration_minutes: parseInt(serveMinutes, 10) || 45,
        tunnel,
      };
    }
    if (kind === "codegen") {
      const ctx = context.split(",").map((s) => s.trim()).filter(Boolean);
      return {
        mode,
        prompt: prompt.trim(),
        language: language.trim() || "python",
        ...(ctx.length ? { context: ctx } : {}),
        ...(mode === "fix" && inputCode.trim() ? { input_code: inputCode } : {}),
        ...(mode === "fix" && errorText.trim() ? { error: errorText.trim() } : {}),
        ...(outFile.trim() ? { output_file: outFile.trim() } : {}),
      };
    }
    if (kind === "video_render") {
      return {
        skill: effSkill,
        prompt: prompt.trim(),
        ...(title.trim() ? { title: title.trim() } : {}),
        ...(filename.trim() ? { filename: filename.trim() } : {}),
        ...durPart,
      };
    }
    return {
      failed_job: failedJob.trim(),
      problem: problem.trim() || "auto",
      ...(effSkill ? { skill: effSkill } : {}),
      ...(prompt.trim() ? { prompt: prompt.trim() } : {}),
      ...durPart,
    };
  };

  const buildChains = () => {
    const on_success: JobTemplate[] = [];
    const on_failure: JobTemplate[] = [];
    if (chainSuccess === "render_fix") {
      on_success.push({
        kind: "render_fix",
        title: "Check and fix the render",
        params: { failed_job: "{{job_id}}", problem: "auto" },
      });
    }
    if (chainSuccess === "video_render") {
      on_success.push({
        kind: "video_render",
        title: title.trim() || "Render the result",
        params: { skill: effSkill, prompt_from_parent: true },
      });
    }
    if (chainFailure === "codegen") {
      on_failure.push({
        kind: "codegen",
        title: "Diagnose the failure",
        params: {
          mode: "fix",
          prompt: "This job failed. Find the cause and give a fixed version.",
          error: "{{result_text}}",
          language: language.trim() || "python",
        },
      });
    }
    return { on_success, on_failure };
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    if ((kind === "video_render" || kind === "codegen") && !prompt.trim()) {
      setError(kind === "video_render" ? "Write the prompt (one short sentence per scene)." : "Describe what the code should do.");
      return;
    }
    if (kind === "codegen" && mode === "fix" && !inputCode.trim() && !errorText.trim()) {
      setError("Paste the code or the error text you want fixed.");
      return;
    }
    if (kind === "render_fix" && !failedJob.trim()) {
      setError("Give the id of the failed render job (find it on the failed job card).");
      return;
    }
    if (kind === "inference" && !model.trim()) {
      setError("Give a Hugging Face model id to host.");
      return;
    }
    const params = buildParams();
    setBusy(true);
    try {
      await adapter.createJob({
        kind,
        title: title.trim() || kindLabel(kind),
        params,
        ...buildChains(),
      });
      setPrompt("");
      setTitle("");
      setInputCode("");
      setErrorText("");
      setProblem("");
      setFailedJob("");
      setFilename("");
      setOutFile("");
      setDuration("");
      setChainSuccess("");
      setChainFailure("");
      await onCreated();
    } catch (err: any) {
      setError(err?.message || "Could not create the job.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="card stack" onSubmit={submit}>
      <div className="row" role="group" aria-label="Job kind">
        {JOB_KINDS.map((k) => (
          <button
            key={k.kind}
            type="button"
            className={`btn btn-small ${kind === k.kind ? "btn-primary" : ""}`}
            onClick={() => setKind(k.kind)}
            disabled={readOnly}
          >
            {k.label}
          </button>
        ))}
      </div>
      <div className="muted small">{active.description}</div>

      <ErrorNote message={error} onClose={() => setError("")} />

      <div className="grid-2">
        <div className="field connect-wide">
          <label htmlFor="jtitle">Title (shown in the dashboard)</label>
          <input
            id="jtitle"
            className="input"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder={kind === "video_render" ? "LUXEN short: The sky whale" : kindLabel(kind)}
            disabled={readOnly}
          />
        </div>

        {(kind === "video_render" || kind === "render_fix") && (
          <div className="field">
            <label htmlFor="jskill">{kind === "render_fix" ? "Skill for the new render (optional)" : "Skill"}</label>
            <select id="jskill" className="select" value={effSkill} onChange={(e) => setSkill(e.target.value)} disabled={readOnly}>
              {skills.length === 0 && <option value="story_cards">story_cards (built in)</option>}
              {skills.map((s) => (
                <option key={s.name} value={s.name}>
                  {s.name}
                </option>
              ))}
            </select>
          </div>
        )}

        {kind === "video_render" && (
          <>
            <div className="field">
              <label htmlFor="jfile">Output file name (optional)</label>
              <input id="jfile" className="input" value={filename} onChange={(e) => setFilename(e.target.value)} placeholder="my-video.mp4" disabled={readOnly} />
            </div>
            <div className="field">
              <label htmlFor="jprompt">Prompt (one short sentence per scene, or the story idea)</label>
              <textarea
                id="jprompt"
                className="textarea"
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="In this world, every island floats in the sky. The crew runs out of water on day two. A blue whale swims past the rope ladder..."
                disabled={readOnly}
              />
            </div>
            <div className="field">
              <label htmlFor="jdur">Target length in seconds (optional)</label>
              <input id="jdur" className="input" value={duration} onChange={(e) => setDuration(e.target.value)} inputMode="decimal" placeholder="auto" disabled={readOnly} />
            </div>
          </>
        )}

        {kind === "codegen" && (
          <>
            <div className="field">
              <label htmlFor="jmode">Task</label>
              <select id="jmode" className="select" value={mode} onChange={(e) => setMode(e.target.value)} disabled={readOnly}>
                <option value="generate">Generate code</option>
                <option value="fix">Fix code or an error</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="jlang">Language</label>
              <input id="jlang" className="input" value={language} onChange={(e) => setLanguage(e.target.value)} placeholder="python" disabled={readOnly} />
            </div>
            <div className="field connect-wide">
              <label htmlFor="jprompt">{mode === "fix" ? "What should the fix do?" : "What should the code do?"}</label>
              <textarea
                id="jprompt"
                className="textarea"
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="Write a script that merges video and audio with ffmpeg and handles a shorter audio track."
                disabled={readOnly}
              />
            </div>
            {mode === "fix" && (
              <>
                <div className="field connect-wide">
                  <label htmlFor="jcode">Code to fix (optional)</label>
                  <textarea id="jcode" className="textarea" value={inputCode} onChange={(e) => setInputCode(e.target.value)} placeholder="Paste the broken code here" disabled={readOnly} />
                </div>
                <div className="field connect-wide">
                  <label htmlFor="jerr">Error message or problem (optional)</label>
                  <textarea id="jerr" className="textarea" value={errorText} onChange={(e) => setErrorText(e.target.value)} placeholder="ffmpeg exited with code 1: ..." disabled={readOnly} />
                </div>
              </>
            )}
            <div className="field">
              <label htmlFor="jctx">Context files from files/ (comma separated, optional)</label>
              <input id="jctx" className="input" value={context} onChange={(e) => setContext(e.target.value)} placeholder="brief-sky-whale.md, style-guide.md" disabled={readOnly} />
            </div>
            <div className="field">
              <label htmlFor="jout">Save the answer as (optional)</label>
              <input id="jout" className="input" value={outFile} onChange={(e) => setOutFile(e.target.value)} placeholder="solution.py" disabled={readOnly} />
            </div>
          </>
        )}

        {kind === "render_fix" && (
          <>
            <div className="field connect-wide">
              <label htmlFor="jfailed">Id of the failed render job</label>
              <input id="jfailed" className="input" value={failedJob} onChange={(e) => setFailedJob(e.target.value)} placeholder="job-20261227-101500-a1b2c3" autoCapitalize="none" spellCheck={false} disabled={readOnly} />
            </div>
            <div className="field connect-wide">
              <label htmlFor="jprob">What looks wrong? (leave empty for auto diagnosis)</label>
              <textarea id="jprob" className="textarea" value={problem} onChange={(e) => setProblem(e.target.value)} placeholder="No audio, wrong size, black frames, cuts off at 4 seconds..." disabled={readOnly} />
            </div>
            <div className="field connect-wide">
              <label htmlFor="jprompt">New prompt for the re-render (optional, empty = reuse the old one)</label>
              <textarea id="jprompt" className="textarea" value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="Leave empty to reuse the prompt of the failed render" disabled={readOnly} />
            </div>
          </>
        )}

        {kind === "inference" && (
          <>
            <div className="field connect-wide">
              <label htmlFor="jmodel">Hugging Face model id</label>
              <input id="jmodel" className="input" value={model} onChange={(e) => setModel(e.target.value)} placeholder="Qwen/Qwen2.5-1.5B-Instruct" disabled={readOnly} />
            </div>
            <div className="field">
              <label htmlFor="jport">Port</label>
              <input id="jport" className="input" value={port} onChange={(e) => setPort(e.target.value)} inputMode="numeric" disabled={readOnly} />
            </div>
            <div className="field">
              <label htmlFor="jserve">Serve for (minutes, 0 = until session ends)</label>
              <input id="jserve" className="input" value={serveMinutes} onChange={(e) => setServeMinutes(e.target.value)} inputMode="numeric" disabled={readOnly} />
            </div>
            <div className="field connect-wide">
              <label className="row" htmlFor="jtunnel" style={{ cursor: "pointer" }}>
                <input id="jtunnel" type="checkbox" checked={tunnel} onChange={(e) => setTunnel(e.target.checked)} disabled={readOnly} />
                <span>Open a public trycloudflare.com URL for the API (saved in state/endpoints/)</span>
              </label>
            </div>
          </>
        )}
      </div>

      <div className="grid-2">
        <div className="field">
          <label htmlFor="chainok">Then, when this job succeeds</label>
          <select id="chainok" className="select" value={chainSuccess} onChange={(e) => setChainSuccess(e.target.value)} disabled={readOnly}>
            <option value="">Nothing - stop here</option>
            <option value="render_fix">Fix and re-render it (render_fix)</option>
            <option value="video_render">Render a video from the result (video_render)</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="chainfail">Then, when this job fails</label>
          <select id="chainfail" className="select" value={chainFailure} onChange={(e) => setChainFailure(e.target.value)} disabled={readOnly}>
            <option value="">Nothing - mark it failed</option>
            <option value="codegen">Let codegen diagnose the error (codegen)</option>
          </select>
        </div>
      </div>
      <div className="hint">
        Chains run in the same shared queue on whichever account is free next. The worker fills in{" "}
        <code>{"{{"}"job_id"{"}}"}</code> and <code>{"{{"}"result_text"{"}}"}</code> in the next job params. Use{" "}
        <code>prompt_from_parent: true</code> to feed a job result into a video render.
      </div>

      <div className="row">
        <button className="btn btn-primary" type="submit" disabled={readOnly || busy}>
          {busy ? "Queuing..." : "Queue job"}
        </button>
        {readOnly && <span className="muted small">Read-only in demo mode. Connect your workspace to create real jobs.</span>}
        {!readOnly && (
          <span className="muted small">
            Goes to <code>queue/pending/</code>. A free worker claims it (one job per account).
          </span>
        )}
      </div>
    </form>
  );
}
