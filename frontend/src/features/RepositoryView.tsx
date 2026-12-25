import { useState, type FormEvent } from "react";
import { ErrorText } from "../components/ErrorText";
import { useApi } from "../hooks/useApi";
import { api } from "../services/api";
import type { Repository, Task } from "../types/api";
import { TaskView } from "./TaskView";

export function RepositoryView({ repo, reload }: { repo: Repository; reload: () => void }) {
  const tasks = useApi<Task[]>(`/repositories/${repo.id}/tasks`, 3000);
  const [type, setType] = useState("ask_question");
  const [text, setText] = useState("");
  const [runTests, setRunTests] = useState(true);
  const [selected, setSelected] = useState<string>();
  const [error, setError] = useState("");

  async function guard(action: () => Promise<unknown>) {
    try { await action(); setError(""); } catch (e) { setError((e as Error).message); }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void guard(async () => {
      const task = await api<Task>(`/repositories/${repo.id}/tasks`,
        { task_type: type, input_text: text, options: { run_tests: runTests } });
      setSelected(task.id);
      setText("");
      await tasks.reload();
    });
  }

  return (
    <section className="space-y-4">
      <div className="card">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">{repo.name}</h2>
          <button className="btn-quiet" disabled={repo.index_status === "indexing"}
            onClick={() => void guard(async () => {
              await api(`/repositories/${repo.id}/index`, undefined, "POST"); reload();
            })}>
            {repo.index_status === "indexing" ? "Indexing…" : "Index"}
          </button>
        </div>
        <ErrorText message={repo.index_error ?? ""} />
        <form onSubmit={submit} className="space-y-2">
          <select className="field" value={type} aria-label="Task type"
            onChange={(e) => setType(e.target.value)}>
            <option value="ask_question">Ask about the code</option>
            <option value="investigate_issue">Investigate a bug</option>
          </select>
          <textarea className="field" rows={3} required minLength={3} value={text}
            aria-label="Question or bug description"
            placeholder="CSV import fails when a row has an empty date"
            onChange={(e) => setText(e.target.value)} />
          {type === "investigate_issue" && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={runTests}
                onChange={(e) => setRunTests(e.target.checked)} />
              Run tests after I approve
            </label>
          )}
          <button className="btn" disabled={repo.index_status !== "ready"}>Start</button>
        </form>
        <ErrorText message={error || tasks.error} />
      </div>
      {tasks.data?.map((task) => (
        <button key={task.id} className="btn-quiet block w-full text-left"
          onClick={() => setSelected(task.id)}>
          <span className="text-xs text-slate-400">{task.status}</span> {task.input_text}
        </button>
      ))}
      {selected && <TaskView key={selected} taskId={selected} />}
    </section>
  );
}
