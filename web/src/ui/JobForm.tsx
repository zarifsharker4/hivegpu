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
  const [model, setModel] = useState("TinyLlama/TinyLlama-1.1B-Chat-v1.0");
  const [port, setPort] = useState("8000");
  const [ttl, setTtl] = useState("20");
  const [endpoint, setEndpoint] = useState("");
  const [task, setTask] = useState("generate");
  const [code, setCode] = useState("");
  const [context, setContext] = useState("");
  const [language, setLanguage] = useState("python");
  const [problem, setProblem] = useState("");
  const [chainSuccess, setChainSuccess] = useState("");
  const [chainFailure, setChainFailure] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const defaultSkill =
    skills.find((s) => s.name.includes("story"))?.name || skills[0]?.name || "";
  const effSkill = skill || defaultSkill;
  const active = JOB_KINDS.find((k) => k.kind === kind) || JOB_KINDS[0];

  const buildParams = (): Record<string, any> => {
    if (kind === "inference") {
      return {
        model: model.trim(),
        port: parseInt(port, 10) || 8000,
        ttl_minutes: parseInt(ttl, 10) || 20,
        ...(endpoint.trim() ? { endpoint_name: endpoint.trim() } : {}),
      };
    }
    if (kind === "codegen") {
      return {
        task,
        prompt: prompt.trim(),
        ...(code.trim() ? { code } : {}),
        ...(context.trim() ? { context: context.split(",").map((s) => s.trim()).filter(Boolean) } : {}),
        language: language.trim() || "python",
        ...(filename.trim() ? { filename: filename.trim() } : {}),
      };
    }
    if (kind === "video_render") {
      return {
        prompt: prompt.trim(),
        ...(effSkill ? { skill: effSkill } : {}),
        ...(title.trim() ? { title: title.trim() } : {}),
        ...(filename.trim() ? { filename: filename.trim() } : {}),
      };
    }
    return {
      filename: filename.trim(),
      problem: problem.trim(),
      ...(effSkill ? { skill: effSkill } : {}),
    };
  };

  const buildChains = (params: Record<string, any>) => {
    const on_success: JobTemplate[] = [];
    const on_failure: JobTemplate[] = [];
    if (chainSuccess === "render_fix") {
      on_success.push({
        kind: "render_fix",
        title: "Check and fix the render",
        params: {
          source_job: "{{job_id}}",
          ...(params.filename ? { filename: params.filename } : {}),
          problem: "Check the video and fix any rendering problem, then re-render.",
        },
      });
    }
    if (chainSuccess === "video_render") {
      on_success.push({
        kind: "video_render",
        title: title.trim() || "Render the result",
        params: {
          prompt: "{{result_text}}",
          ...(effSkill ? { skill: effSkill } : {}),
          ...(filename.trim() ? { filename: filename.trim() } : {}),
        },
      });
    }
    if (chainFailure === "codegen") {
      on_failure.push({
        kind: "codegen",
        title: "Diagnose the failure",
        params: {
          task: "fix",
          prompt: "This job failed. Find the cause and give a fixed version.\n\n{{result_text}}",
          language: language.trim() || "python",
        },
      });
    }
    return { on_success, on_failure };
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    if (kind === "video_render" && !prompt.trim()) {
      setError("Write the prompt (or story lines) for the video.");
      return;
    }
    if (kind === "codegen" && !prompt.trim()) {
      setError("Describe what the code should do, or paste the error to fix.");
      return;
    }
    if (kind === "render_fix" && !filename.trim()) {
      setError("Name the video file to check and fix (the output name from the failed render).");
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
        ...buildChains(params),
      });
      setPrompt("");
      setTitle("");
      setCode("");
      setProblem("");
      setFilename("");
      setChainSuccess("");
      setChainFailure("");
      await onCreated();
    } catch (err: any) {
      setError(err?.message || "Could not create the job.");
    } finally {
      setBusy(false);
    }
  };

  const namePlaceholder =
    kind === "inference" ? "tinyllama-chat" : kind === "video_render" || kind === "render_fix" ? "my-video.mp4" : "solution.py";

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
      <div className="muted small">
        {active.description} {active.needsGpu ? "Runs on a T4 worker." : "Needs a worker session, no GPU use."}
      </div>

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

        {(kind === "video_render" || kind === "codegen" || kind === "render_fix") && (
          <div className="field">
            <label htmlFor="jskill">{kind === "render_fix" ? "Skill (optional, used for the re-render)" : "Skill"}</label>
            <select id="jskill" className="select" value={effSkill} onChange={(e) => setSkill(e.target.value)} disabled={readOnly}>
              {skills.length === 0 && <option value="">story_cards (built in)</option>}
              {skills.map((s) => (
                <option key={s.name} value={s.name}>
                  {s.name}
                </option>
              ))}
            </select>
          </div>
        )}

        {kind === "video_render" && (
          <div className="field">
            <label htmlFor="jfile">Output file name (optional)</label>
            <input id="jfile" className="input" value={filename} onChange={(e) => setFilename(e.target.value)} placeholder="my-video.mp4" disabled={readOnly} />
          </div>
        )}

        {(kind === "video_render" || kind === "codegen") && (
          <div className="field connect-wide">
            <label htmlFor="jprompt">
              {kind === "video_render" ? "Prompt (one short sentence per scene, or the story idea)" : task === "fix" ? "What is wrong, or what should the code do?" : "What should the code do?"}
            </label>
            <textarea
              id="jprompt"
              className="textarea"
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder={
                kind === "video_render"
                  ? "In this world, every island floats in the sky. The crew runs out of water on day two. A blue whale swims past the rope ladder..."
                  : "Write a script that merges video and audio with ffmpeg and handles a shorter audio track."
              }
              disabled={readOnly}
            />
          </div>
        )}

        {kind === "codegen" && (
          <>
            <div className="field">
              <label htmlFor="jtask">Task</label>
              <select id="jtask" className="select" value={task} onChange={(e) => setTask(e.target.value)} disabled={readOnly}>
                <option value="generate">Generate code</option>
                <option value="fix">Fix code or an error</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="jlang">Language</label>
              <input id="jlang" className="input" value={language} onChange={(e) => setLanguage(e.target.value)} placeholder="python" disabled={readOnly} />
            </div>
            {task === "fix" && (
              <div className="field connect-wide">
                <label htmlFor="jcode">Code or error text to fix</label>
                <textarea id="jcode" className="textarea" value={code} onChange={(e) => setCode(e.target.value)} placeholder="Paste the broken code or the traceback here" disabled={readOnly} />
              </div>
            )}
            <div className="field">
              <label htmlFor="jctx">Context files from files/ (comma separated, optional)</label>
              <input id="jctx" className="input" value={context} onChange={(e) => setContext(e.target.value)} placeholder="brief-sky-whale.md, style-guide.md" disabled={readOnly} />
            </div>
            <div className="field">
              <label htmlFor="jcfile">Save the answer as (optional)</label>
              <input id="jcfile" className="input" value={filename} onChange={(e) => setFilename(e.target.value)} placeholder="solution.py" disabled={readOnly} />
            </div>
          </>
        )}

        {kind === "render_fix" && (
          <>
            <div className="field">
              <label htmlFor="jffile">Video file to check and fix</label>
              <input id="jffile" className="input" value={filename} onChange={(e) => setFilename(e.target.value)} placeholder="my-video.mp4" disabled={readOnly} />
            </div>
            <div className="field connect-wide">
              <label htmlFor="jprob">What looks wrong? (optional, leave empty to inspect the file)</label>
              <textarea id="jprob" className="textarea" value={problem} onChange={(e) => setProblem(e.target.value)} placeholder="No audio, wrong size, black frames, cuts off at 4 seconds..." disabled={readOnly} />
            </div>
          </>
        )}

        {kind === "inference" && (
          <>
            <div className="field connect-wide">
              <label htmlFor="jmodel">Hugging Face model id</label>
              <input id="jmodel" className="input" value={model} onChange={(e) => setModel(e.target.value)} placeholder="TinyLlama/TinyLlama-1.1B-Chat-v1.0" disabled={readOnly} />
            </div>
            <div className="field">
              <label htmlFor="jport">Port</label>
              <input id="jport" className="input" value={port} onChange={(e) => setPort(e.target.value)} inputMode="numeric" disabled={readOnly} />
            </div>
            <div className="field">
              <label htmlFor="jttl">Keep the server alive for (minutes)</label>
              <input id="jttl" className="input" value={ttl} onChange={(e) => setTtl(e.target.value)} inputMode="numeric" disabled={readOnly} />
            </div>
            <div className="field connect-wide">
              <label htmlFor="jep">Endpoint name (optional, saved in state/endpoints/ for other jobs)</label>
              <input id="jep" className="input" value={endpoint} onChange={(e) => setEndpoint(e.target.value)} placeholder="tinyllama-chat" disabled={readOnly} />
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
        Chains run in the same shared queue on whichever account is free next. The worker substitutes <code>{"{{"}"job_id"{"}}"}</code> and{" "}
        <code>{"{{"}"result_text"{"}}"}</code> in the next job params.
      </div>

      <div className="row">
        <button className="btn btn-primary" type="submit" disabled={readOnly || busy}>
          {busy ? "Queuing..." : "Queue job"}
        </button>
        {readOnly && <span className="muted small">Read-only in demo mode. Connect your workspace to create real jobs.</span>}
        {!readOnly && (
          <span className="muted small">
            The job goes to <code>queue/pending/</code>. A free worker claims it (one job per account).
          </span>
        )}
      </div>
    </form>
  );
}
