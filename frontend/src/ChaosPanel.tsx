import { useState } from 'react';
import type { Job, Worker } from './api';
import { chaosKillWorker, chaosPartitionWorker, chaosInjectFailure } from './api';

interface ChaosPanelProps {
  jobs: Job[];
  workers: Worker[];
}

export function ChaosPanel({ jobs, workers }: ChaosPanelProps) {
  const [selectedWorker, setSelectedWorker] = useState('');
  const [selectedJob, setSelectedJob] = useState('');
  const [partitionDuration, setPartitionDuration] = useState(30);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [isError, setIsError] = useState(false);

  const aliveWorkers = workers.filter((w) => w.status === 'alive');
  const targetableJobs = jobs.filter(
    (j) => j.status === 'pending' || j.status === 'running' || j.status === 'claimed'
  );

  async function handle(action: () => Promise<void>, successMsg: string) {
    try {
      await action();
      setFeedback(successMsg);
      setIsError(false);
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : 'error');
      setIsError(true);
    }
    setTimeout(() => setFeedback(null), 3000);
  }

  return (
    <div className="chaos-panel">
      <div className="chaos-row">
        <select
          className="chaos-select"
          value={selectedWorker}
          onChange={(e) => setSelectedWorker(e.target.value)}
        >
          <option value="">select worker</option>
          {aliveWorkers.map((w) => (
            <option key={w.id} value={w.id}>{w.name}</option>
          ))}
        </select>
        <button
          className="chaos-btn chaos-btn-danger"
          disabled={!selectedWorker}
          onClick={() => handle(() => chaosKillWorker(selectedWorker), 'kill sent')}
        >
          kill
        </button>
        <button
          className="chaos-btn chaos-btn-warn"
          disabled={!selectedWorker}
          onClick={() => handle(
            () => chaosPartitionWorker(selectedWorker, partitionDuration),
            `partitioned ${partitionDuration}s`
          )}
        >
          partition {partitionDuration}s
        </button>
      </div>

      <div className="chaos-row">
        <select
          className="chaos-select"
          value={selectedJob}
          onChange={(e) => setSelectedJob(e.target.value)}
        >
          <option value="">select job</option>
          {targetableJobs.map((j) => (
            <option key={j.id} value={j.id}>{j.name}</option>
          ))}
        </select>
        <button
          className="chaos-btn chaos-btn-warn"
          disabled={!selectedJob}
          onClick={() => handle(() => chaosInjectFailure(selectedJob), 'failure armed')}
        >
          inject failure
        </button>
      </div>

      {feedback && (
        <div className={`chaos-feedback ${isError ? 'chaos-feedback-error' : 'chaos-feedback-ok'}`}>
          {feedback}
        </div>
      )}
    </div>
  );
}