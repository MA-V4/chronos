const API_BASE = 'http://localhost:8000';

export interface Job {
  id: string;
  name: string;
  job_type: string;
  status: string;
  priority: number;
  retry_count: number;
  max_retries: number;
  result: unknown;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  depends_on: string[];
}

export interface Worker {
  id: string;
  name: string;
  status: string;
  registered_at: string;
  last_heartbeat_at: string | null;
  died_at: string | null;
}

export async function fetchJobs(): Promise<Job[]> {
  const res = await fetch(`${API_BASE}/jobs`);
  if (!res.ok) throw new Error(`failed to fetch jobs: ${res.status}`);
  return res.json();
}

export async function fetchWorkers(): Promise<Worker[]> {
  const res = await fetch(`${API_BASE}/workers`);
  if (!res.ok) throw new Error(`failed to fetch workers: ${res.status}`);
  return res.json();
}
export async function chaosKillWorker(workerId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/chaos/kill-worker/${workerId}`, { method: 'POST' });
  if (!res.ok) throw new Error(`kill failed: ${res.status}`);
}

export async function chaosPartitionWorker(workerId: string, durationSeconds: number): Promise<void> {
  const res = await fetch(
    `${API_BASE}/chaos/partition-worker/${workerId}?duration_seconds=${durationSeconds}`,
    { method: 'POST' }
  );
  if (!res.ok) throw new Error(`partition failed: ${res.status}`);
}

export async function chaosInjectFailure(jobId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/chaos/inject-failure/${jobId}`, { method: 'POST' });
  if (!res.ok) throw new Error(`inject failed: ${res.status}`);
}

export interface ReplayState {
  jobs: {
    id: string;
    name: string;
    status: string;
    retry_count: number;
    error: string | null;
    claimed_by: string | null;
  }[];
  workers: {
    id: string;
    name: string;
    status: string;
    died_at: string | null;
  }[];
}

export async function fetchReplayRange(): Promise<{ earliest: string; latest: string } | null> {
  const res = await fetch(`${API_BASE}/replay/range`);
  if (!res.ok) throw new Error(`replay range failed: ${res.status}`);
  const data = await res.json();
  if (!data.earliest || !data.latest) return null;
  return data;
}

export async function fetchReplay(upTo: string): Promise<ReplayState> {
  const res = await fetch(`${API_BASE}/replay?up_to=${encodeURIComponent(upTo)}`);
  if (!res.ok) throw new Error(`replay failed: ${res.status}`);
  return res.json();
}